from fastapi import HTTPException, status

from core.exception import ExceptionHandler


class ModeratorNotFoundException(Exception):
    def __init__(self):
        super().__init__("Moderator not found")


class ModeratorAlreadyExistsException(Exception):
    def __init__(self):
        super().__init__("Moderator already exists for this community")


class ModeratorExceptionHandler(ExceptionHandler):
    exceptions = {
        ModeratorNotFoundException: HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Moderator not found",
        ),
        ModeratorAlreadyExistsException: HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Moderator already exists for this community",
        ),
    }
