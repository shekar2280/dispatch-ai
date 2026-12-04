from fastapi import Depends, HTTPException, status

from app.core.security import get_current_user
from app.models.user import User


async def require_superadmin(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super-admin authorization required to access platform control operations.",
        )
    return current_user
