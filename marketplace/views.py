import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction, IntegrityError
from django.db.models import Q, Count, Avg
from django.http import HttpResponseForbidden, JsonResponse, FileResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Category, Profile, Project, Proposal, Message, Submission, Review
from .forms import (SignUpForm, LoginForm, ProjectForm, ProposalForm, UserNameForm,
                    ProfileForm, MessageForm, SubmissionForm, ReviewForm)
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
    if category.isdigit():
        projects = projects.filter(categories__id=int(category))
    context = {
        'projects': projects.distinct(),
        'categories': Category.objects.all(),
        'q': q,
        'selected_category': category,
    }
    # Live search: JavaScript asks for ONLY the results part of the page
    if request.GET.get('partial') == '1':
        return render(request, 'marketplace/_project_cards.html', context)
    return render(request, 'marketplace/project_list.html', context)


def project_suggest(request):
    """Autocomplete: returns up to 8 matching project titles as JSON."""
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    titles = (Project.objects.filter(status='Open', title__icontains=q)
              .values_list('title', flat=True).distinct()[:8])
    return JsonResponse(list(titles), safe=False)


WORKSPACE_STATUSES = ('In Progress', 'Submitted', 'Requested Revision', 'Completed')


def project_detail(request, pk):
    project = get_object_or_404(Project, pk=pk)
    is_owner = request.user.is_authenticated and project.employer == request.user
    my_proposal = None
    if request.user.is_authenticated:
        my_proposal = Proposal.objects.filter(project=project, freelancer=request.user).first()
    # Non-open projects are only visible to the owner and to people who sent a proposal
    if project.status != 'Open' and not is_owner and my_proposal is None:
        return render(request, 'marketplace/not_allowed.html',
                      {'message': 'This project is not publicly available.'}, status=404)
    can_propose = (request.user.is_authenticated and not is_owner and not is_admin(request.user)
                   and project.status == 'Open' and my_proposal is None)
    can_open_workspace = (project.status in WORKSPACE_STATUSES and
                          (is_owner or (my_proposal is not None and my_proposal.status == 'Accepted')))
    return render(request, 'marketplace/project_detail.html', {
        'project': project, 'is_owner': is_owner, 'my_proposal': my_proposal,
        'can_propose': can_propose, 'can_open_workspace': can_open_workspace,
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

def rating_summary(user):
    """Returns (list of received reviews, average rating or None, number of reviews)."""
    reviews = Review.objects.filter(reviewee=user).select_related('reviewer', 'project')
    avg = reviews.aggregate(a=Avg('rating'))['a']
    return reviews, (round(avg, 1) if avg else None), reviews.count()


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
    reviews, avg, review_count = rating_summary(request.user)
    return render(request, 'marketplace/profile.html', {
        'user_form': user_form, 'profile_form': profile_form,
        'reviews': reviews, 'avg': avg, 'review_count': review_count,
    })


# =====================================================================
#  PHASE 2: CANCEL, WORKSPACE, MESSAGES, DELIVERY, REVIEWS
# =====================================================================

@login_required
@require_POST
def project_cancel(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer != request.user:
        return HttpResponseForbidden('You can only cancel your own projects.')
    if project.status not in ('Draft', 'Open'):
        messages.error(request, 'Only Draft or Open projects can be cancelled.')
        return redirect('my_projects')
    with transaction.atomic():
        project.change_status('Cancelled')
        project.proposals.filter(status='Pending').update(status='Rejected')
    messages.success(request, 'Project cancelled.')
    return redirect('my_projects')


def get_workspace(user, pk):
    """
    Finds the project and decides the user's role in its workspace:
    'employer', 'freelancer', or None (= not allowed).
    Only the owner and the ACCEPTED freelancer get a role.
    """
    project = get_object_or_404(Project, pk=pk)
    proposal = project.proposals.filter(status='Accepted').select_related('freelancer').first()
    role = None
    if proposal is not None and project.status in WORKSPACE_STATUSES:
        if user == project.employer:
            role = 'employer'
        elif user == proposal.freelancer:
            role = 'freelancer'
    return project, proposal, role


@login_required
def my_workspaces(request):
    projects = (Project.objects
                .filter(Q(employer=request.user) |
                        Q(proposals__freelancer=request.user, proposals__status='Accepted'))
                .filter(status__in=WORKSPACE_STATUSES)
                .distinct().order_by('-updated_at'))
    items = []
    for p in projects:
        unread = p.chat_messages.filter(is_read=False).exclude(sender=request.user).count()
        role = 'Employer' if p.employer == request.user else 'Freelancer'
        items.append({'project': p, 'unread': unread, 'role': role})
    return render(request, 'marketplace/my_workspaces.html', {'items': items})


@login_required
def workspace(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role is None:
        return HttpResponseForbidden('You do not have access to this workspace.')

    # Opening the workspace = reading the messages sent by the other person
    project.chat_messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)

    my_review = Review.objects.filter(project=project, reviewer=request.user).first()
    other_review = Review.objects.filter(project=project, reviewee=request.user).first()
    other_party = proposal.freelancer if role == 'employer' else project.employer

    return render(request, 'marketplace/workspace.html', {
        'project': project,
        'proposal': proposal,
        'role': role,
        'other_party': other_party,
        'chat_messages': project.chat_messages.select_related('sender'),
        'submissions': project.submissions.all(),
        'message_form': MessageForm(),
        'submission_form': SubmissionForm(),
        'review_form': ReviewForm(),
        'my_review': my_review,
        'other_review': other_review,
        # what the current user may do right now (decided in the backend)
        'can_submit': role == 'freelancer' and project.status in ('In Progress', 'Requested Revision'),
        'can_decide': role == 'employer' and project.status == 'Submitted',
        'can_rate': project.status == 'Completed' and my_review is None,
    })


@login_required
@require_POST
def send_message(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role is None:
        return HttpResponseForbidden('You do not have access to this workspace.')
    form = MessageForm(request.POST)
    if form.is_valid():
        Message.objects.create(project=project, sender=request.user, body=form.cleaned_data['body'])
    else:
        messages.error(request, 'The message cannot be empty.')
    return redirect('workspace', pk=pk)


@login_required
@require_POST
def submit_work(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role != 'freelancer':
        return HttpResponseForbidden('Only the selected freelancer can submit work.')
    if project.status not in ('In Progress', 'Requested Revision'):
        messages.error(request, 'Work cannot be submitted in the current project status.')
        return redirect('workspace', pk=pk)
    form = SubmissionForm(request.POST, request.FILES)
    if form.is_valid():
        with transaction.atomic():
            submission = form.save(commit=False)
            submission.project = project
            submission.freelancer = request.user
            submission.save()
            project.change_status('Submitted')
        messages.success(request, 'Your work was submitted to the employer.')
    else:
        for errors in form.errors.values():
            for e in errors:
                messages.error(request, e)
    return redirect('workspace', pk=pk)


@login_required
@require_POST
def approve_work(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role != 'employer':
        return HttpResponseForbidden('Only the project owner can approve the work.')
    submission = project.submissions.filter(status='Pending Review').first()
    if project.status != 'Submitted' or submission is None:
        messages.error(request, 'There is no submitted work to approve.')
        return redirect('workspace', pk=pk)
    with transaction.atomic():
        submission.status = 'Approved'
        submission.save()
        project.change_status('Completed')
    messages.success(request, 'Work approved. The project is now Completed.')
    return redirect('workspace', pk=pk)


@login_required
@require_POST
def request_revision(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role != 'employer':
        return HttpResponseForbidden('Only the project owner can request a revision.')
    submission = project.submissions.filter(status='Pending Review').first()
    if project.status != 'Submitted' or submission is None:
        messages.error(request, 'There is no submitted work to review.')
        return redirect('workspace', pk=pk)
    note = request.POST.get('revision_note', '').strip()
    if not note:
        messages.error(request, 'Please explain what should be changed.')
        return redirect('workspace', pk=pk)
    with transaction.atomic():
        submission.status = 'Revision Requested'
        submission.revision_note = note
        submission.save()
        project.change_status('Requested Revision')
    messages.success(request, 'Revision requested. The freelancer was asked to submit a new version.')
    return redirect('workspace', pk=pk)


@login_required
def download_submission(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    project, proposal, role = get_workspace(request.user, submission.project_id)
    if role is None:
        return HttpResponseForbidden('You do not have access to this file.')
    if not submission.file:
        messages.error(request, 'This submission has no file.')
        return redirect('workspace', pk=project.pk)
    return FileResponse(submission.file.open('rb'), as_attachment=True,
                        filename=os.path.basename(submission.file.name))


@login_required
@require_POST
def submit_review(request, pk):
    project, proposal, role = get_workspace(request.user, pk)
    if role is None:
        return HttpResponseForbidden('Only the two sides of the project can leave a review.')
    if project.status != 'Completed':
        messages.error(request, 'You can only review after the project is Completed.')
        return redirect('workspace', pk=pk)
    if Review.objects.filter(project=project, reviewer=request.user).exists():
        messages.error(request, 'You have already reviewed this project.')
        return redirect('workspace', pk=pk)
    reviewee = proposal.freelancer if role == 'employer' else project.employer
    form = ReviewForm(request.POST)
    if form.is_valid():
        review = form.save(commit=False)
        review.project = project
        review.reviewer = request.user
        review.reviewee = reviewee
        try:
            review.save()
            messages.success(request, 'Thank you! Your review was saved.')
        except IntegrityError:
            messages.error(request, 'You have already reviewed this project.')
    else:
        messages.error(request, 'Please choose a rating and write a feedback.')
    return redirect('workspace', pk=pk)


def public_profile(request, user_id):
    person = get_object_or_404(User, pk=user_id, is_active=True)
    profile, _ = Profile.objects.get_or_create(user=person)
    reviews, avg, review_count = rating_summary(person)
    return render(request, 'marketplace/public_profile.html', {
        'person': person, 'profile': profile,
        'reviews': reviews, 'avg': avg, 'review_count': review_count,
    })