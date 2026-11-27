from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction, IntegrityError
from django.db.models import Q, Count
from django.http import HttpResponseForbidden
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Category, Profile, Project, Proposal
from .forms import SignUpForm, LoginForm, ProjectForm, ProposalForm, UserNameForm, ProfileForm
from .ratelimit import rate_limit


def is_admin(user):
    return user.is_staff or user.is_superuser


# ---------------- AUTH ----------------

def signup_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    form = SignUpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        user = User.objects.create_user(
            username=d['email'], email=d['email'], password=d['password1'],
            first_name=d['first_name'], last_name=d['last_name'],
        )
        Profile.objects.create(user=user)
        login(request, user)
        messages.success(request, 'Your account was created. Welcome!')
        return redirect('home')
    return render(request, 'marketplace/signup.html', {'form': form})


@rate_limit('login', limit=5, period=60)
def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    form = LoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = authenticate(request,
                            username=form.cleaned_data['email'].lower(),
                            password=form.cleaned_data['password'])
        if user is not None:
            login(request, user)
            next_url = request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect('home')
        # generic message: does NOT say whether email or password was wrong
        messages.error(request, 'Invalid email or password.')
    return render(request, 'marketplace/login.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out.')
    return redirect('login')


# ---------------- PROJECTS ----------------

def project_list(request):
    projects = (Project.objects.filter(status='Open')
                .select_related('employer')
                .prefetch_related('categories', 'skills')
                .order_by('-created_at'))
    q = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    if q:
        projects = projects.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if category:
        projects = projects.filter(categories__id=category)
    return render(request, 'marketplace/project_list.html', {
        'projects': projects.distinct(),
        'categories': Category.objects.all(),
        'q': q,
        'selected_category': category,
    })


def project_detail(request, pk):
    project = get_object_or_404(Project, pk=pk)
    is_owner = request.user.is_authenticated and project.employer == request.user
    # Drafts and other non-public projects are only visible to their owner
    if project.status != 'Open' and not is_owner:
        return render(request, 'marketplace/not_allowed.html',
                      {'message': 'This project is not publicly available.'}, status=404)
    my_proposal = None
    if request.user.is_authenticated:
        my_proposal = Proposal.objects.filter(project=project, freelancer=request.user).first()
    can_propose = (request.user.is_authenticated and not is_owner and not is_admin(request.user)
                   and project.status == 'Open' and my_proposal is None)
    return render(request, 'marketplace/project_detail.html', {
        'project': project, 'is_owner': is_owner,
        'my_proposal': my_proposal, 'can_propose': can_propose,
    })


@login_required
def project_create(request):
    if is_admin(request.user):
        messages.error(request, 'Admin accounts cannot create projects.')
        return redirect('home')
    form = ProjectForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        project = form.save(commit=False)
        project.employer = request.user
        project.status = 'Open' if 'publish' in request.POST else 'Draft'
        project.save()
        form.save_m2m()   # saves categories and skills
        messages.success(request, f'Project saved as {project.status}.')
        return redirect('my_projects')
    return render(request, 'marketplace/project_form.html', {'form': form, 'is_edit': False})


@login_required
def project_edit(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer != request.user:
        return HttpResponseForbidden('You can only edit your own projects.')
    if project.status not in ('Draft', 'Open'):
        messages.error(request, 'Projects that are In Progress, Completed or Cancelled cannot be edited.')
        return redirect('my_projects')
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == 'POST' and form.is_valid():
        project = form.save(commit=False)
        if 'publish' in request.POST:
            project.status = 'Open'
        project.save()
        form.save_m2m()
        messages.success(request, 'Project updated successfully.')
        return redirect('my_projects')
    return render(request, 'marketplace/project_form.html',
                  {'form': form, 'is_edit': True, 'project': project})


@login_required
@require_POST
def project_publish(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer != request.user:
        return HttpResponseForbidden('You can only publish your own projects.')
    if project.status != 'Draft':
        messages.error(request, 'Only Draft projects can be published.')
    else:
        project.status = 'Open'
        project.save()
        messages.success(request, 'Project published. It is now Open.')
    return redirect('my_projects')


@login_required
def my_projects(request):
    projects = (Project.objects.filter(employer=request.user)
                .annotate(proposal_count=Count('proposals'))
                .order_by('-created_at'))
    return render(request, 'marketplace/my_projects.html', {'projects': projects})


# ---------------- PROPOSALS ----------------

@login_required
def proposal_submit(request, pk):
    project = get_object_or_404(Project, pk=pk)
    error = None
    if is_admin(request.user):
        error = 'Admin accounts cannot submit proposals.'
    elif project.employer == request.user:
        error = 'You cannot submit a proposal for your own project.'
    elif project.status != 'Open':
        error = 'Proposals can only be submitted for Open projects.'
    elif Proposal.objects.filter(project=project, freelancer=request.user).exists():
        error = 'You have already submitted a proposal for this project.'
    if error:
        messages.error(request, error)
        return redirect('project_detail', pk=pk)

    form = ProposalForm(request.POST or None, project=project)
    if request.method == 'POST' and form.is_valid():
        proposal = form.save(commit=False)
        proposal.project = project
        proposal.freelancer = request.user
        proposal.status = 'Pending'
        try:
            proposal.save()
        except IntegrityError:
            messages.error(request, 'You have already submitted a proposal for this project.')
            return redirect('project_detail', pk=pk)
        messages.success(request, 'Your proposal was submitted successfully.')
        return redirect('my_proposals')
    return render(request, 'marketplace/proposal_form.html', {'form': form, 'project': project})


@login_required
def my_proposals(request):
    proposals = (Proposal.objects.filter(freelancer=request.user)
                 .select_related('project').order_by('-created_at'))
    return render(request, 'marketplace/my_proposals.html', {'proposals': proposals})


@login_required
@require_POST
def proposal_withdraw(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk)
    if proposal.freelancer != request.user:
        return HttpResponseForbidden('This is not your proposal.')
    if proposal.status != 'Pending':
        messages.error(request, 'Only Pending proposals can be withdrawn.')
    else:
        proposal.status = 'Withdrawn'
        proposal.save()
        messages.success(request, 'Proposal withdrawn.')
    return redirect('my_proposals')


@login_required
def review_proposals(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer != request.user:
        return HttpResponseForbidden('Only the project owner can review its proposals.')
    proposals = (project.proposals.select_related('freelancer')
                 .order_by('-created_at'))
    return render(request, 'marketplace/review_proposals.html',
                  {'project': project, 'proposals': proposals})


@login_required
@require_POST
def proposal_accept(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk)
    if proposal.project.employer != request.user:
        return HttpResponseForbidden('Only the project owner can accept proposals.')

    # Everything inside this block happens together, or not at all (atomic transaction)
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=proposal.project_id)
        proposal = Proposal.objects.select_for_update().get(pk=pk)
        if project.status != 'Open' or proposal.status != 'Pending':
            messages.error(request, 'This proposal can no longer be accepted.')
            return redirect('review_proposals', pk=project.pk)

        proposal.status = 'Accepted'
        proposal.save()
        project.status = 'In Progress'
        project.save()
        (Proposal.objects.filter(project=project, status='Pending')
         .exclude(pk=proposal.pk).update(status='Rejected'))

    messages.success(request, 'Proposal accepted. The project is now In Progress.')
    return redirect('review_proposals', pk=project.pk)


@login_required
@require_POST
def proposal_reject(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk)
    if proposal.project.employer != request.user:
        return HttpResponseForbidden('Only the project owner can reject proposals.')
    if proposal.status != 'Pending':
        messages.error(request, 'Only Pending proposals can be rejected.')
    else:
        proposal.status = 'Rejected'
        proposal.save()
        messages.success(request, 'Proposal rejected.')
    return redirect('review_proposals', pk=proposal.project_id)


# ---------------- PROFILE ----------------

@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    user_form = UserNameForm(request.POST or None, instance=request.user)
    profile_form = ProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST' and user_form.is_valid() and profile_form.is_valid():
        user_form.save()
        profile_form.save()
        messages.success(request, 'Profile updated successfully.')
        return redirect('profile')
    return render(request, 'marketplace/profile.html',
                  {'user_form': user_form, 'profile_form': profile_form})