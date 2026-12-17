import hashlib
import secrets
import uuid
from urllib.parse import urlencode

from fastapi import Response
from pydantic import ValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from auth.enums import PasswordResetPurpose
from auth.exception import (
    EmailNotVerifiedException,
    InvalidCredentialsException,
    InvalidPasswordResetTokenException,
    InvalidVerificationCodeException,
    PasswordMismatchException,
)
from auth.schema import (
    EmailVerificationSession,
    ForgotPasswordRequest,
    LoginRequest,
    PasswordResetSession,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    VerifyEmailRequest,
)
from config import (
    EMAIL_VERIFICATION_EXPIRY_SECS,
    FRONTEND_BASE_URL,
    PASSWORD_RESET_EXPIRY_SECS,
)
from core.email.base import EmailService
from core.email.factory import create_email_service
from core.redis.client import RedisClientFactory
from security.jwt.service import JWTService
from user.exception import UserNotFoundException
from user.schema import UserCreate, UserResponse
from user.service import UserService

_PASSWORD_RESET_TOKEN_KEY = "auth:password_reset:token:{token_hash}"
_PASSWORD_RESET_USER_KEY = "auth:password_reset:user:{user_id}"
_EMAIL_VERIFICATION_CODE_KEY = "auth:email_verification:code:{code_hash}"
_EMAIL_VERIFICATION_USER_KEY = "auth:email_verification:user:{user_id}"


class AuthService:
    def __init__(
        self,
        user_service: UserService,
        jwt_service: JWTService,
        email_service: EmailService | None = None,
        redis_client: Redis | None = None,
        *,
        frontend_base_url: str = FRONTEND_BASE_URL,
        password_reset_expiry_secs: int = PASSWORD_RESET_EXPIRY_SECS,
        email_verification_expiry_secs: int = EMAIL_VERIFICATION_EXPIRY_SECS,
    ) -> None:
        self._user_service = user_service
        self._jwt_service = jwt_service
        self._email_service = email_service
        self._redis = (
            redis_client
            if redis_client is not None
            else RedisClientFactory.create()
        )
        self._frontend_base_url = frontend_base_url.rstrip("/")
        self._password_reset_expiry_secs = password_reset_expiry_secs
        self._email_verification_expiry_secs = email_verification_expiry_secs

    async def register(
        self,
        request: RegisterRequest,
        db_sess: AsyncSession,
    ) -> UserResponse:
        user = await self._user_service.create(
            UserCreate(
                username=request.email,
                email=request.email,
                password=request.password,
            ),
            db_sess,
        )
        await self._send_email_verification(user)
        return user

    async def resend_verification(
        self,
        request: ResendVerificationRequest | str,
        db_sess: AsyncSession,
    ) -> None:
        email = (
            request.email
            if isinstance(request, ResendVerificationRequest)
            else request
        )
        user = await self._user_service.find_unverified_by_email(email, db_sess)
        if user is None:
            return
        await self._send_email_verification(user)

    async def verify_email(
        self,
        request: VerifyEmailRequest | str,
        db_sess: AsyncSession,
    ) -> UserResponse:
        code = request.code if isinstance(request, VerifyEmailRequest) else request
        code_hash = self._hash_verification_code(code)
        raw_session = await self._redis.getdel(
            self._verification_code_key(code_hash)
        )
        if raw_session is None:
            raise InvalidVerificationCodeException()

        try:
            session = EmailVerificationSession.model_validate_json(raw_session)
        except ValidationError:
            raise InvalidVerificationCodeException()

        try:
            user = await self._user_service.mark_verified(
                session.user_id, db_sess
            )
        except UserNotFoundException:
            raise InvalidVerificationCodeException()

        user_key = self._verification_user_key(session.user_id)
        if await self._redis.get(user_key) == code_hash:
            await self._redis.delete(user_key)

        return user

    async def login(
        self,
        request: LoginRequest,
        db_sess: AsyncSession,
        rsp: Response | None = None,
    ) -> UserResponse:
        user = await self._user_service.authenticate(
            request.email, request.password, db_sess
        )

        if user is None:
            raise InvalidCredentialsException()

        if not await self._user_service.is_verified(user.id, db_sess):
            raise EmailNotVerifiedException()

        await self._jwt_service.set_cookie(user, db_sess, rsp)
        return user

    async def logout(
        self,
        token: str,
        db_sess: AsyncSession,
        rsp: Response | None = None,
    ) -> UserResponse:
        payload = await self._jwt_service.validate_jwt(token, db_sess)
        user = await self._user_service.get(payload.sub, db_sess)

        await self._jwt_service.clear_token(user, db_sess)

        if rsp is not None:
            self._jwt_service.remove_cookie(rsp)

        return user

    async def forgot_password(
        self,
        request: ForgotPasswordRequest,
        db_sess: AsyncSession,
    ) -> None:
        user = await self._user_service.find_by_email(request.email, db_sess)
        if user is None:
            return

        user_key = self._user_reset_key(user.id)
        old_token_hash = await self._redis.get(user_key)
        if old_token_hash:
            await self._redis.delete(
                self._token_reset_key(str(old_token_hash))
            )

        token = secrets.token_urlsafe(32)
        token_hash = self._hash_reset_token(token)
        session = PasswordResetSession(
            user_id=user.id,
            purpose=PasswordResetPurpose.FORGOT_PASSWORD,
        )
        expiry = self._password_reset_expiry_secs
        pipe = self._redis.pipeline()
        pipe.set(
            self._token_reset_key(token_hash),
            session.model_dump_json(),
            ex=expiry,
        )
        pipe.set(user_key, token_hash, ex=expiry)
        await pipe.execute()

        reset_url = self._build_reset_password_url(token)
        body = (
            "We received a request to reset your Gova password.\n\n"
            f"Reset your password using the link below:\n{reset_url}\n\n"
            "If you did not request a password reset, you can ignore this email."
        )
        await self._get_email_service().send_email(
            user.email,
            "Reset your Gova password",
            body,
        )

    async def reset_password(
        self,
        token: str,
        request: ResetPasswordRequest,
        db_sess: AsyncSession,
    ) -> UserResponse:
        if request.password != request.confirm_password:
            raise PasswordMismatchException()

        token_hash = self._hash_reset_token(token)
        raw_session = await self._redis.getdel(
            self._token_reset_key(token_hash)
        )
        if raw_session is None:
            raise InvalidPasswordResetTokenException()

        try:
            session = PasswordResetSession.model_validate_json(raw_session)
        except ValidationError:
            raise InvalidPasswordResetTokenException()

        if session.purpose != PasswordResetPurpose.FORGOT_PASSWORD:
            raise InvalidPasswordResetTokenException()

        try:
            user = await self._user_service.update_password(
                session.user_id, request.password, db_sess
            )
        except UserNotFoundException:
            raise InvalidPasswordResetTokenException()

        await self._jwt_service.clear_token(user, db_sess)

        user_key = self._user_reset_key(session.user_id)
        if await self._redis.get(user_key) == token_hash:
            await self._redis.delete(user_key)

        return user

    def _get_email_service(self) -> EmailService:
        if self._email_service is None:
            self._email_service = create_email_service()
        return self._email_service

    async def _send_email_verification(self, user: UserResponse) -> None:
        user_key = self._verification_user_key(user.id)
        old_code_hash = await self._redis.get(user_key)
        if old_code_hash:
            await self._redis.delete(
                self._verification_code_key(str(old_code_hash))
            )

        code = await self._generate_verification_code()
        code_hash = self._hash_verification_code(code)
        session = EmailVerificationSession(user_id=user.id)
        expiry = self._email_verification_expiry_secs
        pipe = self._redis.pipeline()
        pipe.set(
            self._verification_code_key(code_hash),
            session.model_dump_json(),
            ex=expiry,
        )
        pipe.set(user_key, code_hash, ex=expiry)
        await pipe.execute()

        body = (
            "Welcome to Gova!\n\n"
            f"Your email verification code is: {code}\n\n"
            "This code expires in 24 hours.\n"
            "If you did not create an account, you can ignore this email."
        )
        await self._get_email_service().send_email(
            user.email,
            "Verify your Gova email",
            body,
        )

    async def _generate_verification_code(self) -> str:
        while True:
            code = f"{secrets.randbelow(1_000_000):06d}"
            code_hash = self._hash_verification_code(code)
            if not await self._redis.exists(
                self._verification_code_key(code_hash)
            ):
                return code

    def _build_reset_password_url(self, token: str) -> str:
        query = urlencode({"token": token})
        return f"{self._frontend_base_url}/reset-password?{query}"

    @staticmethod
    def _hash_reset_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _hash_verification_code(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    @staticmethod
    def _token_reset_key(token_hash: str) -> str:
        return _PASSWORD_RESET_TOKEN_KEY.format(token_hash=token_hash)

    @staticmethod
    def _user_reset_key(user_id: uuid.UUID) -> str:
        return _PASSWORD_RESET_USER_KEY.format(user_id=user_id)

    @staticmethod
    def _verification_code_key(code_hash: str) -> str:
        return _EMAIL_VERIFICATION_CODE_KEY.format(code_hash=code_hash)

    @staticmethod
    def _verification_user_key(user_id: uuid.UUID) -> str:
        return _EMAIL_VERIFICATION_USER_KEY.format(user_id=user_id)
