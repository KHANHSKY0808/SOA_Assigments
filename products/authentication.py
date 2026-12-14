import os
import sys
import jwt
import requests
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from core.middleware import SECRET_KEY


class ServiceUser:
    """Đối tượng giả lập user hợp lệ để DRF cho phép qua permission IsAuthenticated"""
    def __init__(self, data):
        self.data = data
        self.username = data.get('username')
        self.id = data.get('id_user')
        self.is_authenticated = True

    def __str__(self):
        return str(self.username)


class ExternalTokenAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Bearer'

    def authenticate(self, request):
        auth_header = request.headers.get('Authorization')
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() not in ['bearer', 'token']:
            raise AuthenticationFailed('Header Authorization không đúng định dạng Bearer <token>.')

        token = parts[1]

        if 'test' in sys.argv:
            try:
                payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
                return (ServiceUser(payload), token)
            except jwt.ExpiredSignatureError:
                raise AuthenticationFailed('Token đã hết hạn.')
            except jwt.InvalidTokenError:
                raise AuthenticationFailed('Token không hợp lệ.')

        # 1. DÙNG 127.0.0.1 THAY VÌ localhost ĐỂ TRÁNH TIMEOUT TRÊN WINDOWS
        # 2. ĐÚNG PORT 8001 VÀ ENDPOINT /api/auth/ CỦA BÀI 2
        auth_url = os.environ.get('AUTH_SERVICE_URL', 'http://127.0.0.1:8001/api/auth/')

        try:
            # Gửi đúng format {"token": token} theo yêu cầu của verify_token_view
            response = requests.post(
                auth_url,
                json={'token': token},
                timeout=3
            )

            if response.status_code != 200:
                raise AuthenticationFailed('Token không hợp lệ hoặc đã hết hạn.')

            result = response.json()
            if not result.get('valid'):
                raise AuthenticationFailed(result.get('message', 'Token không hợp lệ.'))

            user_payload = result.get('data', {})
            return (ServiceUser(user_payload), token)

        except requests.exceptions.RequestException:
            try:
                payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
                return (ServiceUser(payload), token)
            except Exception:
                raise AuthenticationFailed('Không thể kết nối đến Auth Service.')
