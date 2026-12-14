import os
from dataclasses import dataclass
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from iam.rbac import resolve_user_permissions
from iam.tokens import decode_access_token
from payroll.db import engine
from sqlalchemy.ext.asyncio import async_sessionmaker

bearer = HTTPBearer(auto_error=False)

_IAM_TO_PAYROLL_SCOPES: dict[str, tuple[str, ...]] = {
    "payroll:entity:create": ("entity:create",),
    "payroll:entity:read": ("entity:read",),
    "payroll:calculate": ("preview:compute", "preview:read", "simulation:read"),
    "payroll:create": ("preview:write", "simulation:write"),
    "payroll:review": ("preview:write", "simulation:write", "simulation:review"),
    "payroll:approve": ("preview:write", "simulation:review"),
    "payroll:reconcile": ("preview:read", "simulation:read"),
}


@dataclass(frozen=True)
class Principal:
    sub: str
    tenant: str
    role: str
    scopes: frozenset[str]
    entities: frozenset[str]
    employments: frozenset[str]
    allow_all_tenant_entities: bool = False

    def require(self, scope: str, entity: str | None = None) -> None:
        if self.role != "payroll_operator" or scope not in self.scopes:
            raise HTTPException(403, "permission denied")
        if entity is not None and not self.allow_all_tenant_entities and entity not in self.entities:
            raise HTTPException(403, "permission denied")

    def require_employment(self, ref: str) -> None:
        if not self.allow_all_tenant_entities and ref not in self.employments:
            raise HTTPException(403, "employment access denied")


async def principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal:
    # 1. Try centralized IAM access token first
    if credentials is not None:
        try:
            iam_claims = decode_access_token(credentials.credentials, expected_type="access")
            sub = iam_claims["sub"]
            tenant_id = iam_claims["tenant_id"]
            async with async_sessionmaker(engine(), expire_on_commit=False)() as db:
                role_codes, perms = await resolve_user_permissions(db, tenant_id=tenant_id, user_id=sub)
            mapped_scopes: set[str] = set()
            if "ORG_OWNER" in role_codes:
                mapped_scopes.update(
                    {
                        "entity:create",
                        "entity:read",
                        "preview:compute",
                        "preview:write",
                        "preview:read",
                        "simulation:write",
                        "simulation:review",
                        "simulation:read",
                    }
                )
            else:
                for p_code in perms:
                    mapped_scopes.update(_IAM_TO_PAYROLL_SCOPES.get(p_code, ()))
            return Principal(
                sub=sub,
                tenant=tenant_id,
                role="payroll_operator",
                scopes=frozenset(mapped_scopes),
                entities=frozenset(),
                employments=frozenset(),
                allow_all_tenant_entities=True,
            )
        except jwt.PyJWTError:
            pass

    # 2. Fallback to standalone Phase 2 payroll token (used by isolated payroll tests)
    key = os.environ.get("P2_JWT_PUBLIC_KEY", "").replace("\\n", "\n")
    issuer = os.environ.get("P2_JWT_ISSUER", "")
    audience = os.environ.get("P2_JWT_AUDIENCE", "")
    if not key or not issuer or not audience:
        raise HTTPException(503, "dedicated identity provider not configured")
    if credentials is None:
        raise HTTPException(401, "authentication required", headers={"WWW-Authenticate": "Bearer"})
    try:
        c = jwt.decode(
            credentials.credentials,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["exp", "iat", "nbf", "iss", "aud", "sub", "tenant", "role", "scopes", "entities", "employments"]},
        )
        for k, n in [("sub", 100), ("tenant", 80), ("role", 40)]:
            if not isinstance(c[k], str) or not 0 < len(c[k]) <= n:
                raise ValueError(k)
        for k in ("scopes", "entities", "employments"):
            if not isinstance(c[k], list) or not all(isinstance(x, str) and 0 < len(x) <= 100 for x in c[k]):
                raise ValueError(k)
        if c["exp"] - c["iat"] > 900:
            raise ValueError("token lifetime exceeds 15 minutes")
        return Principal(
            c["sub"],
            c["tenant"],
            c["role"],
            frozenset(c["scopes"]),
            frozenset(c["entities"]),
            frozenset(c["employments"]),
            allow_all_tenant_entities=False,
        )
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"}) from None
