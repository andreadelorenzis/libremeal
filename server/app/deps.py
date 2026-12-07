import ipaddress
import secrets

from fastapi import Header, HTTPException, Request

from . import config


def require_token(authorization: str = Header(default="")):
    if not config.APP_TOKEN:
        raise HTTPException(503, "APP_TOKEN is not set on the server")
    expected = f"Bearer {config.APP_TOKEN}"
    if not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(401, "Invalid token")


def is_private_client(request: Request) -> bool:
    """Request from this PC or from a private network (home LAN)."""
    try:
        ip = ipaddress.ip_address(request.client.host if request.client else "")
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_private


def token_required(request: Request) -> bool:
    return not (config.NO_TOKEN_ON_LAN and is_private_client(request))


def require_dashboard(request: Request, authorization: str = Header(default="")):
    """Operations done from the web app: with NO_TOKEN_ON_LAN, no token is needed from the private network."""
    if token_required(request):
        require_token(authorization)
