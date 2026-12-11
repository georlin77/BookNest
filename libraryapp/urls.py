from django.urls import path
from . import views


urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register, name='register'),
    path('login/', views.login, name='login'),

    # admin
    path('admin-login/', views.admin_login, name='admin_login'),
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('admin-feedback/', views.admin_feedback, name='admin_feedback'),
    path('admin-addbook/', views.admin_addbook, name='admin_addbook'),
    path('admin-managebooks/', views.admin_managebooks, name='admin_managebooks'),
    path('admin-editbook/<int:id>/', views.admin_editbook, name='admin_editbook'),
    path('admin-deletebook/<int:id>/', views.admin_deletebook, name='admin_deletebook'),
    path('admin-checkout/', views.admin_checkout, name='admin_checkout'),
    path('admin-checkin/<int:id>/', views.admin_checkin, name='admin_checkin'),
    path('admin-reservations/', views.admin_reservations, name='admin_reservations'),
    path('admin-issue/<int:id>/', views.admin_issue, name='admin_issue'),
    path('admin-cancelreservation/<int:id>/', views.admin_cancelreservation, name='admin_cancelreservation'),
    path('admin-logout/', views.admin_logout, name='admin_logout'),

    # user
    path('user-home/', views.user_home, name='user_home'),
    path('user-book/<int:id>/', views.user_bookdetail, name='user_bookdetail'),
    path('user-reserve/<int:id>/', views.user_reserve, name='user_reserve'),
    path('user-myreservations/', views.user_myreservations, name='user_myreservations'),
    path('user-cancelreservation/<int:id>/', views.user_cancelreservation, name='user_cancelreservation'),
    path('user-profile/', views.user_profile, name='user_profile'),
    path('user-editprofile/', views.user_editprofile, name='user_editprofile'),
    path('user-feedback/', views.user_feedback, name='user_feedback'),
    path('user-editfeedback/<int:id>/', views.user_editfeedback, name='user_editfeedback'),
    path('user-deletefeedback/<int:id>/', views.user_deletefeedback, name='user_deletefeedback'),
    path('user-logout/', views.user_logout, name='user_logout'),
]