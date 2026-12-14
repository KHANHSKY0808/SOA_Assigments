import datetime
from decimal import Decimal
import jwt
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from core.middleware import SECRET_KEY
from core.models import User
from orders.models import Order, OrderItem
from products.models import Product
from reports.models import OrderReport, ProductReport


class SalesWorkflowEndToEndTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(UserName='sales_tester', Password='password123')
        payload = {
            'id_user': self.user.IdUser,
            'username': self.user.UserName,
            'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=1),
        }
        self.token = jwt.encode(payload, SECRET_KEY, algorithm='HS256')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.token}')

        self.product1 = Product.objects.create(
            name='Bàn phím cơ DareU',
            description='Bàn phím cơ gaming',
            price=Decimal('650000.00'),
            quantity=10,
        )
        self.product2 = Product.objects.create(
            name='Chuột Logitech G304',
            description='Chuột không dây',
            price=Decimal('400000.00'),
            quantity=6,
        )

    def test_client_swagger_schema_and_cors(self):
        """Kiểm tra Client Web UI, Swagger UI, OpenAPI schema JSON và CORS preflight"""
        res_client = self.client.get('/client/')
        self.assertEqual(res_client.status_code, 200)
        self.assertContains(res_client, 'SOA Sales Management Client')

        res_swagger = self.client.get('/swagger/')
        self.assertEqual(res_swagger.status_code, 200)
        self.assertContains(res_swagger, 'SwaggerUIBundle')

        res_schema = self.client.get('/api/schema/')
        self.assertEqual(res_schema.status_code, 200)
        schema_json = res_schema.json()
        self.assertEqual(schema_json['openapi'], '3.0.3')
        self.assertIn('/sales/workflow', schema_json['paths'])

        # Kiểm tra CORS preflight OPTIONS
        res_opt = self.client.options('/orders')
        self.assertEqual(res_opt.status_code, 200)
        self.assertEqual(res_opt['Access-Control-Allow-Origin'], '*')

    def test_partial_put_product_quantity_update(self):
        """Kiểm tra PUT /products/<id> hỗ trợ cập nhật riêng số lượng tồn kho"""
        res = self.client.put(f'/products/{self.product1.id}', {'quantity': 7}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.product1.refresh_from_db()
        self.assertEqual(self.product1.quantity, 7)

    def test_step_by_step_sales_workflow(self):
        """Kiểm tra từng bước quy trình bán hàng: Chọn SP -> Tạo đơn & Cập nhật kho -> Hoàn tất -> Báo cáo -> Thống kê"""
        # Bước 1: Lấy danh sách sản phẩm
        res_prods = self.client.get('/sales/products')
        self.assertEqual(res_prods.status_code, status.HTTP_200_OK)
        self.assertEqual(res_prods.data['count'], 2)

        # Bước 2: Đặt hàng (POST /orders -> POST /order_items -> PUT /products/:id)
        purchase_payload = {
            'customer_name': 'Nguyễn Văn A',
            'customer_email': 'vana@example.com',
            'items': [
                {'product_id': self.product1.id, 'quantity': 2, 'unit_price': '650000.00'},
                {'product_id': self.product2.id, 'quantity': 1, 'unit_price': '400000.00'},
            ],
        }
        res_buy = self.client.post('/sales/purchase', purchase_payload, format='json')
        self.assertEqual(res_buy.status_code, status.HTTP_201_CREATED)
        order_id = res_buy.data['order']['id']
        self.assertEqual(Decimal(str(res_buy.data['order']['total_amount'])), Decimal('1700000.00'))

        # Tồn kho được trừ chính xác (không bị trừ 2 lần)
        self.product1.refresh_from_db()
        self.product2.refresh_from_db()
        self.assertEqual(self.product1.quantity, 8)  # 10 - 2
        self.assertEqual(self.product2.quantity, 5)  # 6 - 1

        # Bước 3: Hoàn tất thanh toán & vận chuyển
        res_comp = self.client.put(f'/sales/orders/{order_id}/complete', {'status': 'completed'}, format='json')
        self.assertEqual(res_comp.status_code, status.HTTP_200_OK)
        self.assertEqual(res_comp.data['order']['status'], 'completed')

        # Bước 4: Lập báo cáo đơn hàng & sản phẩm
        report_payload = {
            'items': [
                {'product_id': self.product1.id, 'total_sold': 2, 'revenue': '1300000.00', 'cost': '900000.00'},
                {'product_id': self.product2.id, 'total_sold': 1, 'revenue': '400000.00', 'cost': '250000.00'},
            ]
        }
        res_rep = self.client.post(f'/sales/orders/{order_id}/report', report_payload, format='json')
        self.assertEqual(res_rep.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Decimal(str(res_rep.data['order_report']['total_revenue'])), Decimal('1700000.00'))
        self.assertEqual(Decimal(str(res_rep.data['order_report']['total_cost'])), Decimal('1150000.00'))
        self.assertEqual(Decimal(str(res_rep.data['order_report']['total_profit'])), Decimal('550000.00'))
        self.assertEqual(len(res_rep.data['product_reports']), 2)

        # Bước 5: Thống kê bán hàng
        res_stats = self.client.get('/sales/statistics')
        self.assertEqual(res_stats.status_code, status.HTTP_200_OK)
        kpi = res_stats.data['kpi']
        self.assertEqual(kpi['total_order_reports'], 1)
        self.assertEqual(kpi['total_units_sold'], 3)
        self.assertEqual(Decimal(kpi['total_revenue']), Decimal('1700000.00'))
        self.assertEqual(Decimal(kpi['total_profit']), Decimal('550000.00'))

    def test_full_end_to_end_workflow_endpoint(self):
        """Kiểm tra POST /sales/workflow chạy trọn quy trình 5 bước trong 1 lệnh"""
        payload = {
            'customer_name': 'Trần Thị B',
            'customer_email': 'thib@example.com',
            'items': [
                {'product_id': self.product1.id, 'quantity': 3, 'unit_price': '650000.00', 'cost': '1300000.00'},
            ],
        }
        res = self.client.post('/sales/workflow', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        summary = res.data['summary']
        self.assertEqual(summary['order_status'], 'completed')
        self.assertEqual(summary['total_units_sold'], 3)
        self.assertEqual(Decimal(summary['total_revenue']), Decimal('1950000.00'))
        self.assertEqual(Decimal(summary['total_cost']), Decimal('1300000.00'))
        self.assertEqual(Decimal(summary['total_profit']), Decimal('650000.00'))

        # Kiểm tra tồn kho còn lại: 10 - 3 = 7
        self.product1.refresh_from_db()
        self.assertEqual(self.product1.quantity, 7)
        self.assertTrue(len(res.data['soa_trace']) >= 7)

    def test_purchase_rejected_when_out_of_stock(self):
        """Kiểm tra từ chối mua hàng nếu vượt quá tồn kho và không tạo đơn rác"""
        payload = {
            'customer_name': 'Lê Văn C',
            'customer_email': 'vanc@example.com',
            'items': [{'product_id': self.product2.id, 'quantity': 99}],
        }
        res = self.client.post('/sales/purchase', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Order.objects.count(), 0)
        self.product2.refresh_from_db()
        self.assertEqual(self.product2.quantity, 6)

    def test_batch_post_reports_products(self):
        """Kiểm tra POST /reports/products hỗ trợ truyền danh sách nhiều sản phẩm cùng lúc"""
        order = Order.objects.create(
            customer_name='Batch Test',
            customer_email='batch@example.com',
            total_amount=Decimal('1700000.00'),
            status='completed',
        )
        OrderItem.objects.create(
            order=order, product_id=self.product1.id, product_name=self.product1.name,
            quantity=2, unit_price=Decimal('650000.00'), total_price=Decimal('1300000.00'),
        )
        OrderItem.objects.create(
            order=order, product_id=self.product2.id, product_name=self.product2.name,
            quantity=1, unit_price=Decimal('400000.00'), total_price=Decimal('400000.00'),
        )
        order_rep = OrderReport.objects.create(
            order_id=order.id,
            total_revenue=Decimal('1700000.00'),
            total_cost=Decimal('1150000.00'),
            total_profit=Decimal('550000.00'),
        )
        batch_payload = {
            'order_report_id': order_rep.id,
            'items': [
                {'product_id': self.product1.id, 'total_sold': 2, 'revenue': '1300000.00', 'cost': '900000.00'},
                {'product_id': self.product2.id, 'total_sold': 1, 'revenue': '400000.00', 'cost': '250000.00'},
            ],
        }
        res = self.client.post('/reports/products', batch_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(res.data), 2)
        self.assertEqual(ProductReport.objects.filter(order_report=order_rep).count(), 2)
