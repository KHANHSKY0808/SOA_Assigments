from decimal import Decimal
from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from .authentication import ExternalTokenAuthentication
from .orchestrator import SOAServiceClient


DEFAULT_COST_RATE = Decimal('0.70')


def _to_decimal(val, default=Decimal('0.00')):
    try:
        return Decimal(str(val))
    except Exception:
        return default


def _format_money_str(val):
    return str(val.quantize(Decimal('0.01')))


class SalesProductsAPIView(APIView):
    """
    Bước 1: Lấy danh sách sản phẩm từ Product Service (GET localhost:8001/products)
    và bổ sung thông tin nghiệp vụ (trạng thái tồn kho, giá vốn ước tính).
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))
        code, products = soa.call('product', 'GET', '/products', step_label='1. Lấy danh sách sản phẩm')

        if code != 200 or not isinstance(products, list):
            return Response(
                {'error': 'Không thể lấy danh sách sản phẩm từ Product Service', 'soa_trace': soa.trace},
                status=code or status.HTTP_502_BAD_GATEWAY
            )

        enriched = []
        for prod in products:
            price = _to_decimal(prod.get('price'))
            qty = int(prod.get('quantity', 0))
            suggested_cost = (price * DEFAULT_COST_RATE).quantize(Decimal('0.01'))
            enriched.append({
                **prod,
                'in_stock': qty > 0,
                'suggested_unit_cost': str(suggested_cost),
            })

        return Response({
            'count': len(enriched),
            'products': enriched,
            'soa_trace': soa.trace,
        }, status=status.HTTP_200_OK)


class SalesPurchaseAPIView(APIView):
    """
    Bước 1 & 2: Quy trình đặt hàng của khách hàng.
    Thực hiện tuần tự các API theo đặc tả SOA:
      1. GET  localhost:8001/products          (Kiểm tra thông tin & tồn kho)
      2. POST localhost:8002/orders            (Khởi tạo đơn hàng)
      3. POST localhost:8002/order_items       (Thêm từng sản phẩm vào đơn hàng)
      4. PUT  localhost:8001/products/<id>     (Cập nhật giảm số lượng tồn kho)
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = request.data
        customer_name = data.get('customer_name')
        customer_email = data.get('customer_email')
        items_input = data.get('items', [])

        if not customer_name or not customer_email:
            return Response(
                {'error': "Vui lòng cung cấp đầy đủ 'customer_name' và 'customer_email'"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(items_input, list) or len(items_input) == 0:
            return Response(
                {'error': "Vui lòng chọn ít nhất 1 sản phẩm trong danh sách 'items'"},
                status=status.HTTP_400_BAD_REQUEST
            )

        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))

        # Bước 1: Lấy danh sách sản phẩm để kiểm tra giá và tồn kho
        prod_code, products_list = soa.call('product', 'GET', '/products', step_label='Bước 1: Lấy danh sách sản phẩm')
        if prod_code != 200 or not isinstance(products_list, list):
            return Response(
                {'error': 'Không thể kết nối Product Service để kiểm tra tồn kho', 'soa_trace': soa.trace},
                status=status.HTTP_502_BAD_GATEWAY
            )

        product_map = {int(p['id']): p for p in products_list}

        # Kiểm tra hợp lệ toàn bộ giỏ hàng trước khi tạo đơn (gom nhóm theo product_id để tránh vượt tồn kho)
        requested_totals = {}
        prepared_items = []
        for idx, raw_item in enumerate(items_input):
            pid = raw_item.get('product_id')
            qty = raw_item.get('quantity')
            if not pid or qty is None:
                return Response(
                    {'error': f"Mặt hàng thứ {idx + 1} phải có 'product_id' và 'quantity'"},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                pid = int(pid)
                qty = int(qty)
                if qty <= 0:
                    return Response(
                        {'error': f"Số lượng của sản phẩm ID {pid} phải lớn hơn 0"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
            except (ValueError, TypeError):
                return Response(
                    {'error': f"product_id hoặc quantity của mặt hàng thứ {idx + 1} không hợp lệ"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            prod = product_map.get(pid)
            if not prod:
                return Response(
                    {'error': f"Không tìm thấy sản phẩm với ID {pid}", 'soa_trace': soa.trace},
                    status=status.HTTP_404_NOT_FOUND
                )

            requested_totals[pid] = requested_totals.get(pid, 0) + qty
            available = int(prod.get('quantity', 0))
            if requested_totals[pid] > available:
                return Response(
                    {
                        'error': f"Sản phẩm '{prod['name']}' (ID: {pid}) không đủ tồn kho. "
                                 f"Hiện còn: {available}, tổng yêu cầu: {requested_totals[pid]}",
                        'soa_trace': soa.trace,
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            unit_price = _to_decimal(raw_item.get('unit_price') or prod.get('price'))
            prepared_items.append({
                'product_id': pid,
                'product_name': prod['name'],
                'quantity': qty,
                'unit_price': unit_price,
                'line_total': (unit_price * qty).quantize(Decimal('0.01')),
                'original_product': prod,
            })

        # Bước 2A: POST /orders -> Tạo đơn hàng mới (trạng thái pending)
        order_code, order_data = soa.call(
            'order',
            'POST',
            '/orders',
            payload={
                'customer_name': customer_name,
                'customer_email': customer_email,
                'status': 'pending',
            },
            step_label='Bước 2A: Tạo đơn hàng (POST /orders)',
        )
        if order_code != 201 or not isinstance(order_data, dict):
            return Response(
                {'error': 'Tạo đơn hàng thất bại', 'detail': order_data, 'soa_trace': soa.trace},
                status=order_code or status.HTTP_502_BAD_GATEWAY
            )

        order_id = order_data['id']
        created_items = []

        # Bước 2B: POST /order_items -> Thêm từng mặt hàng vào đơn hàng
        for item in prepared_items:
            item_code, item_data = soa.call(
                'order',
                'POST',
                '/order_items',
                payload={
                    'order_id': order_id,
                    'product_id': item['product_id'],
                    'product_name': item['product_name'],
                    'quantity': item['quantity'],
                    'unit_price': _format_money_str(item['unit_price']),
                    'skip_stock_update': True,
                },
                step_label=f"Bước 2B: Thêm sản phẩm #{item['product_id']} vào đơn (POST /order_items)",
            )
            if item_code != 201:
                return Response(
                    {'error': f"Thêm mặt hàng #{item['product_id']} thất bại", 'detail': item_data, 'soa_trace': soa.trace},
                    status=item_code or status.HTTP_502_BAD_GATEWAY
                )
            created_items.append(item_data)

        # Bước 2C: PUT /products/:id -> Cập nhật số lượng tồn kho sản phẩm
        updated_products = []
        for pid, total_qty_ordered in requested_totals.items():
            prod = product_map[pid]
            new_qty = int(prod['quantity']) - total_qty_ordered
            upd_code, upd_data = soa.call(
                'product',
                'PUT',
                f'/products/{pid}',
                payload={
                    'name': prod['name'],
                    'description': prod.get('description', ''),
                    'price': str(prod['price']),
                    'quantity': new_qty,
                },
                step_label=f"Bước 2C: Cập nhật tồn kho sản phẩm #{pid} ({prod['quantity']} -> {new_qty})",
            )
            if upd_code != 200:
                return Response(
                    {'error': f"Cập nhật tồn kho sản phẩm #{pid} thất bại", 'detail': upd_data, 'soa_trace': soa.trace},
                    status=upd_code or status.HTTP_502_BAD_GATEWAY
                )
            updated_products.append(upd_data)

        # Lấy lại chi tiết đơn hàng đã cập nhật tổng tiền
        _, refreshed_order = soa.call(
            'order',
            'GET',
            f'/orders/{order_id}',
            step_label=f'Xác nhận đơn hàng #{order_id} sau khi thêm mặt hàng',
        )

        return Response({
            'message': f'Đặt hàng thành công! Mã đơn hàng: #{order_id}',
            'order': refreshed_order or order_data,
            'order_items': created_items,
            'updated_products': updated_products,
            'soa_trace': soa.trace,
        }, status=status.HTTP_201_CREATED)


class SalesCompleteOrderAPIView(APIView):
    """
    Bước 3: Cập nhật trạng thái đơn hàng sau khi hoàn tất thanh toán & vận chuyển (bên thứ 3).
      PUT localhost:8002/orders/:id  -> {"status": "completed"}
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def put(self, request, pk):
        new_status = request.data.get('status', 'completed')
        payment_method = request.data.get('payment_method', 'Chuyển khoản / VNPay (3rd-party)')
        shipping_provider = request.data.get('shipping_provider', 'Giao Hàng Nhanh (3rd-party)')

        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))
        code, order_data = soa.call(
            'order',
            'PUT',
            f'/orders/{pk}',
            payload={'status': new_status},
            step_label=f"Bước 3: Cập nhật trạng thái đơn #{pk} -> '{new_status}' (PUT /orders/{pk})",
        )

        if code != 200:
            return Response(
                {'error': 'Cập nhật trạng thái đơn hàng thất bại', 'detail': order_data, 'soa_trace': soa.trace},
                status=code or status.HTTP_502_BAD_GATEWAY
            )

        return Response({
            'message': f"Đơn hàng #{pk} đã chuyển trạng thái sang '{new_status}'",
            'payment_info': {
                'method': payment_method,
                'status': 'paid' if new_status == 'completed' else new_status,
            },
            'shipping_info': {
                'provider': shipping_provider,
                'status': 'delivered' if new_status == 'completed' else new_status,
            },
            'order': order_data,
            'soa_trace': soa.trace,
        }, status=status.HTTP_200_OK)


class SalesCreateReportAPIView(APIView):
    """
    Bước 4: Tạo báo cáo cho đơn hàng và từng sản phẩm trong đơn hàng.
      1. POST localhost:8003/reports/orders
      2. POST localhost:8003/reports/products
         Tham số từng sản phẩm: {product_id, total_sold, revenue, cost}
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))
        cost_rate = _to_decimal(request.data.get('cost_rate'), DEFAULT_COST_RATE)
        custom_items = request.data.get('items')

        # Lấy thông tin đơn hàng từ Order Service
        ord_code, order_data = soa.call(
            'order',
            'GET',
            f'/orders/{pk}',
            step_label=f'Lấy chi tiết đơn hàng #{pk} để lập báo cáo',
        )
        if ord_code != 200 or not isinstance(order_data, dict):
            return Response(
                {'error': f'Không tìm thấy đơn hàng #{pk}', 'detail': order_data, 'soa_trace': soa.trace},
                status=ord_code or status.HTTP_404_NOT_FOUND
            )

        # Xây dựng danh sách {product_id, total_sold, revenue, cost}
        report_items = []
        if isinstance(custom_items, list) and len(custom_items) > 0:
            for item in custom_items:
                pid = int(item['product_id'])
                sold = int(item.get('total_sold', 1))
                rev = _to_decimal(item.get('revenue'))
                cost = (
                    _to_decimal(item['cost'])
                    if item.get('cost') is not None
                    else (rev * cost_rate).quantize(Decimal('0.01'))
                )
                report_items.append({
                    'product_id': pid,
                    'total_sold': sold,
                    'revenue': rev,
                    'cost': cost,
                })
        else:
            for it in order_data.get('items', []):
                sold = int(it['quantity'])
                rev = _to_decimal(it['total_price'])
                cost = (rev * cost_rate).quantize(Decimal('0.01'))
                report_items.append({
                    'product_id': int(it['product_id']),
                    'total_sold': sold,
                    'revenue': rev,
                    'cost': cost,
                })

        total_revenue = sum((it['revenue'] for it in report_items), Decimal('0.00'))
        total_cost = sum((it['cost'] for it in report_items), Decimal('0.00'))

        # Bước 4A: POST /reports/orders
        or_code, order_report = soa.call(
            'report',
            'POST',
            '/reports/orders',
            payload={
                'order_id': pk,
                'total_revenue': _format_money_str(total_revenue),
                'total_cost': _format_money_str(total_cost),
                'auto_create_product_reports': False,
            },
            step_label=f'Bước 4A: Tạo báo cáo đơn hàng #{pk} (POST /reports/orders)',
        )
        if or_code != 201 or not isinstance(order_report, dict):
            return Response(
                {'error': 'Tạo báo cáo đơn hàng thất bại', 'detail': order_report, 'soa_trace': soa.trace},
                status=or_code or status.HTTP_502_BAD_GATEWAY
            )

        order_report_id = order_report['id']
        created_product_reports = []

        # Bước 4B: POST /reports/products cho từng sản phẩm
        for it in report_items:
            pr_code, prod_rep = soa.call(
                'report',
                'POST',
                '/reports/products',
                payload={
                    'order_report_id': order_report_id,
                    'product_id': it['product_id'],
                    'total_sold': it['total_sold'],
                    'revenue': _format_money_str(it['revenue']),
                    'cost': _format_money_str(it['cost']),
                },
                step_label=f"Bước 4B: Tạo báo cáo sản phẩm #{it['product_id']} (POST /reports/products)",
            )
            if pr_code != 201:
                return Response(
                    {'error': f"Tạo báo cáo sản phẩm #{it['product_id']} thất bại", 'detail': prod_rep, 'soa_trace': soa.trace},
                    status=pr_code or status.HTTP_502_BAD_GATEWAY
                )
            created_product_reports.append(prod_rep)

        # Lấy lại chi tiết order_report hoàn chỉnh
        _, final_order_report = soa.call(
            'report',
            'GET',
            f'/reports/orders/{order_report_id}',
            step_label=f'Xác nhận báo cáo đơn hàng #{order_report_id}',
        )

        return Response({
            'message': f'Đã tạo báo cáo thành công cho đơn hàng #{pk}',
            'order_report': final_order_report or order_report,
            'product_reports': created_product_reports,
            'soa_trace': soa.trace,
        }, status=status.HTTP_201_CREATED)


class SalesFullWorkflowAPIView(APIView):
    """
    Chạy trọn vẹn quy trình bán hàng 5 bước trong 1 API duy nhất (dễ dàng kiểm thử trên Postman / Swagger):
      Bước 1: GET  /products                -> Chọn & kiểm tra tồn kho sản phẩm
      Bước 2: POST /orders                  -> Tạo đơn hàng
              POST /order_items             -> Thêm mặt hàng vào đơn
              PUT  /products/:id            -> Trừ số lượng tồn kho sản phẩm
      Bước 3: PUT  /orders/:id              -> Hoàn tất thanh toán & vận chuyển (status: "completed")
      Bước 4: POST /reports/orders          -> Tạo báo cáo đơn hàng
              POST /reports/products        -> Tạo báo cáo từng sản phẩm
      Bước 5: GET  /reports/orders/:id      -> Truy vấn thống kê kết quả
              GET  /reports/products/:id
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = request.data
        customer_name = data.get('customer_name')
        customer_email = data.get('customer_email')
        items_input = data.get('items', [])
        cost_rate = _to_decimal(data.get('cost_rate'), DEFAULT_COST_RATE)
        final_status = data.get('status', 'completed')

        if not customer_name or not customer_email:
            return Response(
                {'error': "Vui lòng cung cấp 'customer_name' và 'customer_email'"},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not isinstance(items_input, list) or not items_input:
            return Response(
                {'error': "Vui lòng cung cấp danh sách sản phẩm 'items'"},
                status=status.HTTP_400_BAD_REQUEST
            )

        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))

        # --- BƯỚC 1: Chọn sản phẩm từ Product Service ---
        prod_code, products_list = soa.call('product', 'GET', '/products', step_label='Bước 1: GET /products')
        if prod_code != 200 or not isinstance(products_list, list):
            return Response(
                {'error': 'Không thể lấy danh sách sản phẩm', 'soa_trace': soa.trace},
                status=status.HTTP_502_BAD_GATEWAY
            )

        product_map = {int(p['id']): p for p in products_list}
        requested_totals = {}
        prepared_items = []

        for raw_item in items_input:
            pid = int(raw_item['product_id'])
            qty = int(raw_item.get('quantity', 1))
            if qty <= 0:
                return Response({'error': 'Số lượng phải lớn hơn 0'}, status=status.HTTP_400_BAD_REQUEST)

            prod = product_map.get(pid)
            if not prod:
                return Response(
                    {'error': f'Sản phẩm ID {pid} không tồn tại', 'soa_trace': soa.trace},
                    status=status.HTTP_404_NOT_FOUND
                )

            requested_totals[pid] = requested_totals.get(pid, 0) + qty
            if requested_totals[pid] > int(prod['quantity']):
                return Response(
                    {
                        'error': f"Sản phẩm '{prod['name']}' không đủ tồn kho (còn {prod['quantity']}, đặt {requested_totals[pid]})",
                        'soa_trace': soa.trace,
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            unit_price = _to_decimal(raw_item.get('unit_price') or prod['price'])
            line_revenue = (unit_price * qty).quantize(Decimal('0.01'))
            if raw_item.get('cost') is not None:
                line_cost = _to_decimal(raw_item['cost']).quantize(Decimal('0.01'))
            elif raw_item.get('unit_cost') is not None:
                line_cost = (_to_decimal(raw_item['unit_cost']) * qty).quantize(Decimal('0.01'))
            else:
                line_cost = (line_revenue * cost_rate).quantize(Decimal('0.01'))

            prepared_items.append({
                'product_id': pid,
                'product_name': prod['name'],
                'quantity': qty,
                'unit_price': unit_price,
                'revenue': line_revenue,
                'cost': line_cost,
            })

        # --- BƯỚC 2: Tạo đơn hàng, thêm order_items, cập nhật tồn kho sản phẩm ---
        ord_code, order_data = soa.call(
            'order', 'POST', '/orders',
            payload={'customer_name': customer_name, 'customer_email': customer_email, 'status': 'pending'},
            step_label='Bước 2A: POST /orders',
        )
        if ord_code != 201:
            return Response({'error': 'Tạo đơn hàng thất bại', 'detail': order_data, 'soa_trace': soa.trace}, status=ord_code)

        order_id = order_data['id']
        created_items = []
        for it in prepared_items:
            ic, idata = soa.call(
                'order', 'POST', '/order_items',
                payload={
                    'order_id': order_id,
                    'product_id': it['product_id'],
                    'product_name': it['product_name'],
                    'quantity': it['quantity'],
                    'unit_price': _format_money_str(it['unit_price']),
                    'skip_stock_update': True,
                },
                step_label=f"Bước 2B: POST /order_items (product #{it['product_id']})",
            )
            if ic != 201:
                return Response({'error': 'Thêm mặt hàng thất bại', 'detail': idata, 'soa_trace': soa.trace}, status=ic)
            created_items.append(idata)

        updated_products = []
        for pid, ordered_qty in requested_totals.items():
            prod = product_map[pid]
            new_qty = int(prod['quantity']) - ordered_qty
            pc, pdata = soa.call(
                'product', 'PUT', f'/products/{pid}',
                payload={
                    'name': prod['name'],
                    'description': prod.get('description', ''),
                    'price': str(prod['price']),
                    'quantity': new_qty,
                },
                step_label=f"Bước 2C: PUT /products/{pid} (quantity: {prod['quantity']} -> {new_qty})",
            )
            if pc != 200:
                return Response({'error': 'Cập nhật tồn kho thất bại', 'detail': pdata, 'soa_trace': soa.trace}, status=pc)
            updated_products.append(pdata)

        # --- BƯỚC 3: Hoàn tất thanh toán & vận chuyển -> PUT /orders/:id ---
        comp_code, completed_order = soa.call(
            'order', 'PUT', f'/orders/{order_id}',
            payload={'status': final_status},
            step_label=f"Bước 3: PUT /orders/{order_id} (status='{final_status}')",
        )
        if comp_code != 200:
            return Response({'error': 'Cập nhật trạng thái đơn hàng thất bại', 'detail': completed_order, 'soa_trace': soa.trace}, status=comp_code)

        # --- BƯỚC 4: Tạo báo cáo đơn hàng & báo cáo sản phẩm ---
        total_revenue = sum((it['revenue'] for it in prepared_items), Decimal('0.00'))
        total_cost = sum((it['cost'] for it in prepared_items), Decimal('0.00'))

        orc, order_report = soa.call(
            'report', 'POST', '/reports/orders',
            payload={
                'order_id': order_id,
                'total_revenue': _format_money_str(total_revenue),
                'total_cost': _format_money_str(total_cost),
                'auto_create_product_reports': False,
            },
            step_label='Bước 4A: POST /reports/orders',
        )
        if orc != 201:
            return Response({'error': 'Tạo báo cáo đơn hàng thất bại', 'detail': order_report, 'soa_trace': soa.trace}, status=orc)

        order_report_id = order_report['id']
        created_product_reports = []
        for it in prepared_items:
            prc, prdata = soa.call(
                'report', 'POST', '/reports/products',
                payload={
                    'order_report_id': order_report_id,
                    'product_id': it['product_id'],
                    'total_sold': it['quantity'],
                    'revenue': _format_money_str(it['revenue']),
                    'cost': _format_money_str(it['cost']),
                },
                step_label=f"Bước 4B: POST /reports/products (product #{it['product_id']})",
            )
            if prc != 201:
                return Response({'error': 'Tạo báo cáo sản phẩm thất bại', 'detail': prdata, 'soa_trace': soa.trace}, status=prc)
            created_product_reports.append(prdata)

        # --- BƯỚC 5: Truy vấn thống kê kết quả ---
        _, order_report_detail = soa.call(
            'report', 'GET', f'/reports/orders/{order_report_id}',
            step_label=f'Bước 5A: GET /reports/orders/{order_report_id}',
        )
        product_report_details = []
        for pr in created_product_reports:
            _, pr_detail = soa.call(
                'report', 'GET', f"/reports/products/{pr['id']}",
                step_label=f"Bước 5B: GET /reports/products/{pr['id']}",
            )
            product_report_details.append(pr_detail)

        total_profit = total_revenue - total_cost
        profit_margin = (
            float((total_profit / total_revenue * Decimal('100')).quantize(Decimal('0.01')))
            if total_revenue > 0 else 0.0
        )

        return Response({
            'message': f'Hoàn tất quy trình bán hàng cho đơn hàng #{order_id}!',
            'summary': {
                'order_id': order_id,
                'order_status': final_status,
                'items_count': len(created_items),
                'total_units_sold': sum(it['quantity'] for it in prepared_items),
                'total_revenue': _format_money_str(total_revenue),
                'total_cost': _format_money_str(total_cost),
                'total_profit': _format_money_str(total_profit),
                'profit_margin_percent': profit_margin,
            },
            'order': completed_order,
            'updated_products': updated_products,
            'order_report': order_report_detail,
            'product_reports': product_report_details,
            'soa_trace': soa.trace,
        }, status=status.HTTP_201_CREATED)


class SalesStatisticsAPIView(APIView):
    """
    Bước 5: Tổng hợp thống kê bán hàng từ Report Service & Product Service.
      - GET localhost:8003/reports/orders
      - GET localhost:8003/reports/products
      - GET localhost:8001/products
    """
    authentication_classes = [ExternalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        soa = SOAServiceClient(auth_token=getattr(request, 'auth', None))
        oc, order_reports = soa.call('report', 'GET', '/reports/orders', step_label='GET /reports/orders')
        pc, product_reports = soa.call('report', 'GET', '/reports/products', step_label='GET /reports/products')
        _, products = soa.call('product', 'GET', '/products', step_label='GET /products')

        if oc != 200 or pc != 200:
            return Response(
                {'error': 'Không thể truy vấn dữ liệu thống kê từ Report Service', 'soa_trace': soa.trace},
                status=status.HTTP_502_BAD_GATEWAY
            )

        order_reports = order_reports if isinstance(order_reports, list) else []
        product_reports = product_reports if isinstance(product_reports, list) else []
        products = products if isinstance(products, list) else []
        product_name_map = {int(p['id']): p['name'] for p in products}

        total_revenue = sum((_to_decimal(r.get('total_revenue')) for r in order_reports), Decimal('0.00'))
        total_cost = sum((_to_decimal(r.get('total_cost')) for r in order_reports), Decimal('0.00'))
        total_profit = sum((_to_decimal(r.get('total_profit')) for r in order_reports), Decimal('0.00'))
        total_units_sold = sum((int(r.get('total_sold', 0)) for r in product_reports), 0)

        profit_margin = (
            float((total_profit / total_revenue * Decimal('100')).quantize(Decimal('0.01')))
            if total_revenue > 0 else 0.0
        )

        # Tổng hợp theo từng sản phẩm (Top sản phẩm bán chạy)
        by_product = {}
        for pr in product_reports:
            pid = int(pr['product_id'])
            entry = by_product.setdefault(pid, {
                'product_id': pid,
                'product_name': product_name_map.get(pid, f'Sản phẩm #{pid}'),
                'total_sold': 0,
                'revenue': Decimal('0.00'),
                'cost': Decimal('0.00'),
                'profit': Decimal('0.00'),
                'report_count': 0,
            })
            entry['total_sold'] += int(pr.get('total_sold', 0))
            entry['revenue'] += _to_decimal(pr.get('revenue'))
            entry['cost'] += _to_decimal(pr.get('cost'))
            entry['profit'] += _to_decimal(pr.get('profit'))
            entry['report_count'] += 1

        top_products = sorted(by_product.values(), key=lambda x: x['revenue'], reverse=True)
        for tp in top_products:
            tp['revenue'] = _format_money_str(tp['revenue'])
            tp['cost'] = _format_money_str(tp['cost'])
            tp['profit'] = _format_money_str(tp['profit'])

        enriched_product_reports = [
            {**pr, 'product_name': product_name_map.get(int(pr['product_id']), f"Sản phẩm #{pr['product_id']}")}
            for pr in product_reports
        ]

        return Response({
            'kpi': {
                'total_order_reports': len(order_reports),
                'total_product_reports': len(product_reports),
                'total_units_sold': total_units_sold,
                'total_revenue': _format_money_str(total_revenue),
                'total_cost': _format_money_str(total_cost),
                'total_profit': _format_money_str(total_profit),
                'profit_margin_percent': profit_margin,
            },
            'top_products': top_products,
            'order_reports': order_reports,
            'product_reports': enriched_product_reports,
            'soa_trace': soa.trace,
        }, status=status.HTTP_200_OK)


def sales_client_view(request):
    """Render giao diện web thân thiện cho người dùng (Client UI)"""
    return render(request, 'sales/client.html')


def swagger_ui_view(request):
    """Render trang Swagger UI tương tác cho toàn bộ hệ thống SOA"""
    return render(request, 'sales/swagger.html')
