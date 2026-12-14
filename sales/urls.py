from django.urls import path, re_path
from .views import (
    SalesProductsAPIView,
    SalesPurchaseAPIView,
    SalesCompleteOrderAPIView,
    SalesCreateReportAPIView,
    SalesFullWorkflowAPIView,
    SalesStatisticsAPIView,
    sales_client_view,
    swagger_ui_view,
)
from .schema import openapi_schema_view

urlpatterns = [
    # Giao diện Client & Swagger UI
    path('', sales_client_view, name='sales-home'),
    path('client/', sales_client_view, name='sales-client'),
    path('swagger/', swagger_ui_view, name='swagger-ui'),
    path('api/schema/', openapi_schema_view, name='openapi-schema'),

    # Sales Workflow Orchestrator REST APIs
    re_path(r'^sales/products/?$', SalesProductsAPIView.as_view(), name='sales-products'),
    re_path(r'^sales/purchase/?$', SalesPurchaseAPIView.as_view(), name='sales-purchase'),
    re_path(r'^sales/orders/(?P<pk>\d+)/complete/?$', SalesCompleteOrderAPIView.as_view(), name='sales-order-complete'),
    re_path(r'^sales/orders/(?P<pk>\d+)/report/?$', SalesCreateReportAPIView.as_view(), name='sales-order-report'),
    re_path(r'^sales/workflow/?$', SalesFullWorkflowAPIView.as_view(), name='sales-full-workflow'),
    re_path(r'^sales/statistics/?$', SalesStatisticsAPIView.as_view(), name='sales-statistics'),
]

