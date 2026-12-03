from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from .ratelimit import rate_limit

urlpatterns = [
    path('', views.project_list, name='home'),
    path('signup/', views.signup_view, name='signup'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Password reset (built into Django), with rate limiting on the "forgot" form
    path('password-reset/', rate_limit('forgot', limit=3, period=300)(
        auth_views.PasswordResetView.as_view(template_name='marketplace/auth/reset_form.html')),
        name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='marketplace/auth/reset_done.html'), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='marketplace/auth/reset_confirm.html'), name='password_reset_confirm'),
    path('reset/complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='marketplace/auth/reset_complete.html'), name='password_reset_complete'),

    path('projects/new/', views.project_create, name='project_create'),
    path('projects/<int:pk>/', views.project_detail, name='project_detail'),
    path('projects/<int:pk>/edit/', views.project_edit, name='project_edit'),
    path('projects/<int:pk>/publish/', views.project_publish, name='project_publish'),
    path('projects/<int:pk>/propose/', views.proposal_submit, name='proposal_submit'),
    path('projects/<int:pk>/proposals/', views.review_proposals, name='review_proposals'),
    path('my-projects/', views.my_projects, name='my_projects'),

    path('my-proposals/', views.my_proposals, name='my_proposals'),
    path('proposals/<int:pk>/withdraw/', views.proposal_withdraw, name='proposal_withdraw'),
    path('proposals/<int:pk>/accept/', views.proposal_accept, name='proposal_accept'),
    path('proposals/<int:pk>/reject/', views.proposal_reject, name='proposal_reject'),

        path('projects/suggest/', views.project_suggest, name='project_suggest'),
    path('projects/<int:pk>/cancel/', views.project_cancel, name='project_cancel'),

    path('workspaces/', views.my_workspaces, name='my_workspaces'),
    path('workspace/<int:pk>/', views.workspace, name='workspace'),
    path('workspace/<int:pk>/message/', views.send_message, name='send_message'),
    path('workspace/<int:pk>/submit/', views.submit_work, name='submit_work'),
    path('workspace/<int:pk>/approve/', views.approve_work, name='approve_work'),
    path('workspace/<int:pk>/revision/', views.request_revision, name='request_revision'),
    path('workspace/<int:pk>/review/', views.submit_review, name='submit_review'),
    path('submissions/<int:pk>/download/', views.download_submission, name='download_submission'),

    path('users/<int:user_id>/', views.public_profile, name='public_profile'),

    path('profile/', views.profile_view, name='profile'),
]