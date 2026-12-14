import os
import sys
import requests
from rest_framework.test import APIClient


def _strip_suffix(url, suffix):
    url = url.rstrip('/')
    if url.endswith(suffix):
        return url[: -len(suffix)]
    return url


def get_service_bases():
    product_env = os.environ.get('PRODUCT_SERVICE_URL', 'http://127.0.0.1:8001/products')
    order_env = os.environ.get('ORDER_SERVICE_URL', 'http://127.0.0.1:8002/orders')
    report_env = os.environ.get('REPORT_SERVICE_URL', 'http://127.0.0.1:8003/reports')

    product_base = _strip_suffix(_strip_suffix(product_env, '/products'), '/api')
    order_base = _strip_suffix(_strip_suffix(order_env, '/orders'), '/api')
    report_base = _strip_suffix(_strip_suffix(report_env, '/reports'), '/api')
    return {
        'product': product_base,
        'order': order_base,
        'report': report_base,
    }


class SOAServiceClient:
    """
    Client điều phối gọi các dịch vụ SOA (Product :8001, Order :8002, Report :8003)
    và ghi nhận lịch sử gọi API (SOA Trace) để phục vụ kiểm thử & minh họa quy trình.
    """

    def __init__(self, auth_token=None):
        self.auth_token = auth_token
        self.bases = get_service_bases()
        self.trace = []

    def _headers(self):
        headers = {'Content-Type': 'application/json'}
        if self.auth_token:
            headers['Authorization'] = f'Bearer {self.auth_token}'
        return headers

    def call(self, service_key, method, path, payload=None, step_label=''):
        base = self.bases[service_key].rstrip('/')
        full_url = f"{base}{path}"
        method_upper = method.upper()

        status_code = None
        data = None
        mode = 'http'

        # Khi chạy unit test, gọi trực tiếp nội bộ qua DRF APIClient để đảm bảo tốc độ và cách ly test DB
        if 'test' in sys.argv:
            status_code, data = self._internal_call(method_upper, path, payload)
            mode = 'internal-test'
        else:
            try:
                resp = requests.request(
                    method=method_upper,
                    url=full_url,
                    json=payload if method_upper in ('POST', 'PUT', 'PATCH') else None,
                    headers=self._headers(),
                    timeout=3,
                )
                status_code = resp.status_code
                try:
                    data = resp.json() if resp.content else None
                except ValueError:
                    data = {'raw': resp.text}
            except requests.exceptions.RequestException:
                # Dự phòng gọi nội bộ nếu chạy 1 server duy nhất (không chạy Docker đủ 4 cổng)
                status_code, data = self._internal_call(method_upper, path, payload)
                mode = 'local-fallback'

        self.trace.append({
            'step': step_label,
            'service': service_key,
            'method': method_upper,
            'url': full_url,
            'mode': mode,
            'status_code': status_code,
            'request': payload,
            'response': data,
        })
        return status_code, data

    def _internal_call(self, method_upper, path, payload):
        client = APIClient()
        if self.auth_token:
            client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.auth_token}')
        func = getattr(client, method_upper.lower())
        if method_upper in ('POST', 'PUT', 'PATCH'):
            resp = func(path, payload or {}, format='json')
        else:
            resp = func(path)
        return resp.status_code, getattr(resp, 'data', None)

