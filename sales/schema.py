from django.http import JsonResponse


def openapi_schema_view(request):
    """Trả về đặc tả OpenAPI 3.0.3 đầy đủ cho toàn bộ hệ thống SOA để hiển thị trên Swagger UI"""
    current_origin = request.build_absolute_uri('/').rstrip('/')

    servers = [{'url': current_origin, 'description': 'Current Server (Active Origin)'}]
    for url, desc in [
        ('http://localhost:8001', 'Service 1 - Auth & Product Service (Port 8001)'),
        ('http://localhost:8002', 'Service 2 - Order Management Service (Port 8002)'),
        ('http://localhost:8003', 'Service 3 - Report Management Service (Port 8003)'),
        ('http://localhost:8004', 'Service 4 - Sales Workflow & Client (Port 8004)'),
    ]:
        if url != current_origin:
            servers.append({'url': url, 'description': desc})

    bearer_sec = [{'BearerAuth': []}]

    schema = {
        'openapi': '3.0.3',
        'info': {
            'title': 'SOA Sales Management System API',
            'version': '1.0.0',
            'description': (
                'Tài liệu OpenAPI / Swagger cho hệ thống bán hàng hướng dịch vụ (SOA) gồm:\n'
                '- **Auth & Product Service** (`localhost:8001`)\n'
                '- **Order Management Service** (`localhost:8002`)\n'
                '- **Report Management Service** (`localhost:8003`)\n'
                '- **Sales Workflow Orchestrator** (`localhost:8004`)\n\n'
                '**Hướng dẫn nhanh:** Gọi `POST /login/` (tài khoản `admin` / `admin123`), '
                'copy giá trị `token`, sau đó bấm nút **Authorize** ở góc trên bên phải và dán token để kiểm thử toàn bộ API.'
            ),
        },
        'servers': servers,
        'components': {
            'securitySchemes': {
                'BearerAuth': {
                    'type': 'http',
                    'scheme': 'bearer',
                    'bearerFormat': 'JWT',
                    'description': 'Nhập JWT token nhận được từ API POST /login/',
                }
            }
        },
        'tags': [
            {'name': '1. Auth Service (:8001)', 'description': 'Đăng nhập và xác thực JWT Token'},
            {'name': '2. Product Service (:8001)', 'description': 'Quản lý danh mục sản phẩm và số lượng tồn kho'},
            {'name': '3. Order Service (:8002)', 'description': 'Quản lý đơn hàng và chi tiết mặt hàng'},
            {'name': '4. Report Service (:8003)', 'description': 'Báo cáo doanh thu, chi phí, lợi nhuận theo đơn hàng và sản phẩm'},
            {'name': '5. Sales Workflow (:8004)', 'description': 'Điều phối quy trình bán hàng đầu-cuối (End-to-End SOA Workflow)'},
        ],
        'paths': {
            # --- AUTH ---
            '/login/': {
                'post': {
                    'tags': ['1. Auth Service (:8001)'],
                    'summary': 'Đăng nhập và nhận JWT Token',
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['userName', 'password'],
                                    'properties': {
                                        'userName': {'type': 'string', 'example': 'admin'},
                                        'password': {'type': 'string', 'example': 'admin123'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Đăng nhập thành công, trả về JWT token'}},
                }
            },
            '/auth/': {
                'post': {
                    'tags': ['1. Auth Service (:8001)'],
                    'summary': 'Kiểm tra tính hợp lệ của JWT Token',
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['token'],
                                    'properties': {'token': {'type': 'string', 'example': '<JWT_TOKEN>'}},
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Token hợp lệ'}, '401': {'description': 'Token không hợp lệ hoặc hết hạn'}},
                }
            },

            # --- PRODUCTS ---
            '/products': {
                'get': {
                    'tags': ['2. Product Service (:8001)'],
                    'summary': 'Bước 1: Lấy danh sách sản phẩm',
                    'security': bearer_sec,
                    'responses': {'200': {'description': 'Danh sách sản phẩm và tồn kho hiện tại'}},
                },
                'post': {
                    'tags': ['2. Product Service (:8001)'],
                    'summary': 'Thêm sản phẩm mới',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['name', 'price', 'quantity'],
                                    'properties': {
                                        'name': {'type': 'string', 'example': 'Chuột Logitech G304'},
                                        'description': {'type': 'string', 'example': 'Chuột không dây Lightspeed'},
                                        'price': {'type': 'string', 'example': '790000.00'},
                                        'quantity': {'type': 'integer', 'example': 20},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã tạo sản phẩm mới'}},
                },
            },
            '/products/{id}': {
                'get': {
                    'tags': ['2. Product Service (:8001)'],
                    'summary': 'Lấy chi tiết sản phẩm theo ID',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Chi tiết sản phẩm'}, '404': {'description': 'Không tìm thấy sản phẩm'}},
                },
                'put': {
                    'tags': ['2. Product Service (:8001)'],
                    'summary': 'Bước 2C: Cập nhật thông tin / số lượng tồn kho sản phẩm',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'properties': {
                                        'name': {'type': 'string', 'example': 'Bàn phím cơ DareU'},
                                        'price': {'type': 'string', 'example': '650000.00'},
                                        'quantity': {'type': 'integer', 'example': 13},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Đã cập nhật sản phẩm'}},
                },
                'delete': {
                    'tags': ['2. Product Service (:8001)'],
                    'summary': 'Xóa sản phẩm',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'204': {'description': 'Đã xóa sản phẩm'}},
                },
            },

            # --- ORDERS ---
            '/orders': {
                'get': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Lấy danh sách đơn hàng',
                    'security': bearer_sec,
                    'parameters': [
                        {
                            'name': 'status',
                            'in': 'query',
                            'required': False,
                            'schema': {'type': 'string', 'enum': ['pending', 'completed', 'cancelled']},
                        }
                    ],
                    'responses': {'200': {'description': 'Danh sách đơn hàng'}},
                },
                'post': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Bước 2A: Tạo đơn hàng mới',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['customer_name', 'customer_email'],
                                    'properties': {
                                        'customer_name': {'type': 'string', 'example': 'Nguyễn Văn A'},
                                        'customer_email': {'type': 'string', 'example': 'vana@example.com'},
                                        'status': {'type': 'string', 'example': 'pending'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã tạo đơn hàng mới'}},
                },
            },
            '/orders/{id}': {
                'get': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Lấy chi tiết đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Chi tiết đơn hàng'}},
                },
                'put': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Bước 3: Cập nhật trạng thái đơn hàng (completed / cancelled)',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['status'],
                                    'properties': {
                                        'status': {
                                            'type': 'string',
                                            'enum': ['pending', 'completed', 'cancelled'],
                                            'example': 'completed',
                                        }
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Đã cập nhật trạng thái đơn hàng'}},
                },
                'delete': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Xóa đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'204': {'description': 'Đã xóa đơn hàng'}},
                },
            },
            '/order_items': {
                'get': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Lấy danh sách mặt hàng trong đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'order_id', 'in': 'query', 'required': False, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Danh sách mặt hàng'}},
                },
                'post': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Bước 2B: Thêm sản phẩm vào đơn hàng',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['order_id', 'product_id', 'quantity'],
                                    'properties': {
                                        'order_id': {'type': 'integer', 'example': 1},
                                        'product_id': {'type': 'integer', 'example': 1},
                                        'quantity': {'type': 'integer', 'example': 2},
                                        'unit_price': {'type': 'string', 'example': '650000.00'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã thêm mặt hàng vào đơn hàng'}},
                },
            },
            '/order_items/{id}': {
                'get': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Lấy chi tiết một mặt hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Chi tiết mặt hàng'}},
                },
                'put': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Cập nhật mặt hàng trong đơn',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'properties': {
                                        'quantity': {'type': 'integer', 'example': 3},
                                        'unit_price': {'type': 'string', 'example': '650000.00'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Đã cập nhật mặt hàng'}},
                },
                'delete': {
                    'tags': ['3. Order Service (:8002)'],
                    'summary': 'Xóa mặt hàng khỏi đơn',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'204': {'description': 'Đã xóa mặt hàng'}},
                },
            },

            # --- REPORTS ---
            '/reports/orders': {
                'get': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 5: Lấy danh sách tất cả báo cáo theo đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'order_id', 'in': 'query', 'required': False, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Danh sách báo cáo đơn hàng'}},
                },
                'post': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 4A: Tạo báo cáo đơn hàng mới',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['order_id'],
                                    'properties': {
                                        'order_id': {'type': 'integer', 'example': 1},
                                        'total_cost': {'type': 'string', 'example': '910000.00'},
                                        'auto_create_product_reports': {'type': 'boolean', 'example': False},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã tạo báo cáo đơn hàng'}},
                },
            },
            '/reports/orders/{id}': {
                'get': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 5: Lấy chi tiết báo cáo một đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Chi tiết báo cáo đơn hàng'}},
                },
                'delete': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Xóa báo cáo đơn hàng',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'204': {'description': 'Đã xóa báo cáo đơn hàng'}},
                },
            },
            '/reports/products': {
                'get': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 5: Lấy danh sách tất cả báo cáo theo sản phẩm',
                    'security': bearer_sec,
                    'parameters': [
                        {'name': 'product_id', 'in': 'query', 'required': False, 'schema': {'type': 'integer'}},
                        {'name': 'order_report_id', 'in': 'query', 'required': False, 'schema': {'type': 'integer'}},
                    ],
                    'responses': {'200': {'description': 'Danh sách báo cáo sản phẩm'}},
                },
                'post': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 4B: Tạo báo cáo sản phẩm mới (hỗ trợ đơn lẻ hoặc danh sách)',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['product_id'],
                                    'properties': {
                                        'order_report_id': {'type': 'integer', 'example': 1},
                                        'product_id': {'type': 'integer', 'example': 1},
                                        'total_sold': {'type': 'integer', 'example': 2},
                                        'revenue': {'type': 'string', 'example': '1300000.00'},
                                        'cost': {'type': 'string', 'example': '910000.00'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã tạo báo cáo sản phẩm'}},
                },
            },
            '/reports/products/{id}': {
                'get': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Bước 5: Lấy chi tiết báo cáo một sản phẩm',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'Chi tiết báo cáo sản phẩm'}},
                },
                'delete': {
                    'tags': ['4. Report Service (:8003)'],
                    'summary': 'Xóa báo cáo sản phẩm',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'204': {'description': 'Đã xóa báo cáo sản phẩm'}},
                },
            },

            # --- SALES ORCHESTRATOR ---
            '/sales/products': {
                'get': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Bước 1 (Orchestrator): Lấy danh sách sản phẩm kèm tồn kho & giá vốn gợi ý',
                    'security': bearer_sec,
                    'responses': {'200': {'description': 'Danh sách sản phẩm và SOA trace'}},
                }
            },
            '/sales/purchase': {
                'post': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Bước 1-2 (Orchestrator): Đặt hàng (GET products -> POST orders -> POST order_items -> PUT products)',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['customer_name', 'customer_email', 'items'],
                                    'properties': {
                                        'customer_name': {'type': 'string', 'example': 'Nguyễn Văn A'},
                                        'customer_email': {'type': 'string', 'example': 'vana@example.com'},
                                        'items': {
                                            'type': 'array',
                                            'items': {
                                                'type': 'object',
                                                'properties': {
                                                    'product_id': {'type': 'integer', 'example': 1},
                                                    'quantity': {'type': 'integer', 'example': 2},
                                                    'unit_price': {'type': 'string', 'example': '650000.00'},
                                                },
                                            },
                                        },
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đặt hàng thành công kèm SOA trace'}},
                }
            },
            '/sales/orders/{id}/complete': {
                'put': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Bước 3 (Orchestrator): Xác nhận hoàn tất thanh toán & vận chuyển',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'requestBody': {
                        'required': False,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'properties': {
                                        'status': {'type': 'string', 'example': 'completed'},
                                        'payment_method': {'type': 'string', 'example': 'VNPay'},
                                        'shipping_provider': {'type': 'string', 'example': 'Giao Hàng Nhanh'},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'200': {'description': 'Đã cập nhật trạng thái hoàn tất'}},
                }
            },
            '/sales/orders/{id}/report': {
                'post': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Bước 4 (Orchestrator): Tạo báo cáo đơn hàng & báo cáo sản phẩm',
                    'security': bearer_sec,
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'requestBody': {
                        'required': False,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'properties': {
                                        'cost_rate': {'type': 'number', 'example': 0.7},
                                        'items': {
                                            'type': 'array',
                                            'items': {
                                                'type': 'object',
                                                'properties': {
                                                    'product_id': {'type': 'integer', 'example': 1},
                                                    'total_sold': {'type': 'integer', 'example': 2},
                                                    'revenue': {'type': 'string', 'example': '1300000.00'},
                                                    'cost': {'type': 'string', 'example': '910000.00'},
                                                },
                                            },
                                        },
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Đã tạo báo cáo đơn hàng & sản phẩm'}},
                }
            },
            '/sales/workflow': {
                'post': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Chạy trọn bộ quy trình bán hàng 5 bước (Mua -> Thanh toán -> Báo cáo -> Thống kê)',
                    'security': bearer_sec,
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['customer_name', 'customer_email', 'items'],
                                    'properties': {
                                        'customer_name': {'type': 'string', 'example': 'Trần Thị B'},
                                        'customer_email': {'type': 'string', 'example': 'thib@example.com'},
                                        'cost_rate': {'type': 'number', 'example': 0.7},
                                        'items': {
                                            'type': 'array',
                                            'items': {
                                                'type': 'object',
                                                'properties': {
                                                    'product_id': {'type': 'integer', 'example': 1},
                                                    'quantity': {'type': 'integer', 'example': 2},
                                                    'unit_price': {'type': 'string', 'example': '650000.00'},
                                                    'cost': {'type': 'string', 'example': '900000.00'},
                                                },
                                            },
                                        },
                                    },
                                }
                            }
                        },
                    },
                    'responses': {'201': {'description': 'Hoàn tất toàn bộ quy trình bán hàng 5 bước'}},
                }
            },
            '/sales/statistics': {
                'get': {
                    'tags': ['5. Sales Workflow (:8004)'],
                    'summary': 'Bước 5 (Orchestrator): Thống kê bán hàng tổng hợp (KPI, Top sản phẩm, Báo cáo)',
                    'security': bearer_sec,
                    'responses': {'200': {'description': 'Dữ liệu thống kê bán hàng'}},
                }
            },
        },
    }
    return JsonResponse(schema)

