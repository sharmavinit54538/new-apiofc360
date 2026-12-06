import os
from dataclasses import dataclass
import jwt
from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

bearer=HTTPBearer(auto_error=False)
@dataclass(frozen=True)
class Principal:
    sub:str
    tenant:str
    role:str
    scopes:frozenset[str]
    entities:frozenset[str]
    employments:frozenset[str]
    def require(self, scope, entity=None):
        if self.role!='payroll_operator' or scope not in self.scopes or (entity is not None and entity not in self.entities):
            raise HTTPException(403,'permission denied')
    def require_employment(self, ref):
        if ref not in self.employments: raise HTTPException(403,'employment access denied')

def principal(credentials:HTTPAuthorizationCredentials|None=Depends(bearer)):
    key=os.environ.get('P2_JWT_PUBLIC_KEY','').replace('\\n','\n')
    issuer=os.environ.get('P2_JWT_ISSUER',''); audience=os.environ.get('P2_JWT_AUDIENCE','')
    if not key or not issuer or not audience: raise HTTPException(503,'dedicated identity provider not configured')
    if credentials is None: raise HTTPException(401,'authentication required',headers={'WWW-Authenticate':'Bearer'})
    try:
        c=jwt.decode(credentials.credentials,key,algorithms=['RS256'],issuer=issuer,audience=audience,options={'require':['exp','iat','nbf','iss','aud','sub','tenant','role','scopes','entities','employments']})
        for k,n in [('sub',100),('tenant',80),('role',40)]:
            if not isinstance(c[k],str) or not 0<len(c[k])<=n: raise ValueError(k)
        for k in ('scopes','entities','employments'):
            if not isinstance(c[k],list) or not all(isinstance(x,str) and 0<len(x)<=100 for x in c[k]): raise ValueError(k)
        if c['exp']-c['iat']>900: raise ValueError('token lifetime exceeds 15 minutes')
        return Principal(c['sub'],c['tenant'],c['role'],frozenset(c['scopes']),frozenset(c['entities']),frozenset(c['employments']))
    except (jwt.PyJWTError,ValueError,TypeError,KeyError):
        raise HTTPException(401,'invalid token',headers={'WWW-Authenticate':'Bearer'}) from None
