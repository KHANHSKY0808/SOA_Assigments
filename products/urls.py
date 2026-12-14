from django.urls import re_path
from .views import ProductListCreateAPIView, ProductDetailAPIView

urlpatterns = [
    re_path(r'^products/?$', ProductListCreateAPIView.as_view(), name='product-list-create'),
    re_path(r'^products/(?P<pk>\d+)/?$', ProductDetailAPIView.as_view(), name='product-detail'),
]
