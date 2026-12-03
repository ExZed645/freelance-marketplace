from decimal import Decimal
from django.db import models
from django.db.models import Q
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Skill(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Profile(models.Model):
    # one profile per user (like user_profiles table)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    phone_number = models.CharField(max_length=20, blank=True)
    title = models.CharField(max_length=150, blank=True)
    bio = models.TextField(blank=True)
    location = models.CharField(max_length=100, blank=True)
    skills = models.ManyToManyField(Skill, blank=True)  # like user_skills table

    def __str__(self):
        return f'Profile of {self.user.email}'


class Project(models.Model):
    PRICING_CHOICES = [('Fixed', 'Fixed Price'), ('Hourly', 'Hourly')]
    STATUS_CHOICES = [
         ('Draft', 'Draft'), ('Open', 'Open'), ('In Progress', 'In Progress'),
        ('Submitted', 'Submitted'), ('Requested Revision', 'Requested Revision'),
        ('Completed', 'Completed'), ('Cancelled', 'Cancelled'),
    ]
    # Which status can move to which (the project lifecycle)
    ALLOWED_TRANSITIONS = {
        'Draft': ['Open', 'Cancelled'],
        'Open': ['In Progress', 'Cancelled'],
        'In Progress': ['Submitted'],
        'Submitted': ['Requested Revision', 'Completed'],
        'Requested Revision': ['Submitted'],
        'Completed': [],
        'Cancelled': [],
    }

    employer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='projects')
    title = models.CharField(max_length=200)
    description = models.TextField()
    pricing_type = models.CharField(max_length=20, choices=PRICING_CHOICES)
    budget = models.DecimalField(max_digits=12, decimal_places=2,
                                 validators=[MinValueValidator(Decimal('0.01'))])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Draft')
    deadline = models.DateField(null=True, blank=True)
    categories = models.ManyToManyField(Category)   # like project_categories
    skills = models.ManyToManyField(Skill)          # like project_skills
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(budget__gt=0), name='project_budget_positive'),
        ]

    def __str__(self):
        return self.title

    def change_status(self, new_status):
        """Change status only if the lifecycle allows it. Otherwise raise an error."""
        if new_status not in self.ALLOWED_TRANSITIONS.get(self.status, []):
            raise ValueError(f'Cannot change status from {self.status} to {new_status}.')
        self.status = new_status
        self.save() 


class Proposal(models.Model):
    STATUS_CHOICES = [
        ('Pending', 'Pending'), ('Accepted', 'Accepted'),
        ('Rejected', 'Rejected'), ('Withdrawn', 'Withdrawn'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='proposals')
    freelancer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='proposals')
    proposed_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                          validators=[MinValueValidator(Decimal('0.01'))])
    estimated_days = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    estimated_hours = models.PositiveIntegerField(null=True, blank=True,
                                                  validators=[MinValueValidator(1)])
    cover_letter = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # one proposal per freelancer per project (even if Withdrawn)
            models.UniqueConstraint(fields=['project', 'freelancer'], name='unique_freelancer_project'),
            # at most ONE accepted proposal per project
            models.UniqueConstraint(fields=['project'], condition=Q(status='Accepted'),
                                    name='one_accepted_proposal_per_project'),
            models.CheckConstraint(condition=Q(proposed_amount__gt=0), name='proposal_amount_positive'),
        ]

    def __str__(self):
        return f'{self.freelancer.email} -> {self.project.title}'


class Message(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='chat_messages')
    sender = models.ForeignKey(User, on_delete=models.PROTECT, related_name='sent_messages')
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.sender.email}: {self.body[:30]}'


class Submission(models.Model):
    STATUS_CHOICES = [
        ('Pending Review', 'Pending Review'),
        ('Approved', 'Approved'),
        ('Revision Requested', 'Revision Requested'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='submissions')
    freelancer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='submissions')
    description = models.TextField()
    link = models.URLField(blank=True)
    file = models.FileField(upload_to='submissions/%Y/%m/', blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='Pending Review')
    revision_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Submission for {self.project.title} ({self.status})'


class Review(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='reviews')
    reviewer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='given_reviews')
    reviewee = models.ForeignKey(User, on_delete=models.PROTECT, related_name='received_reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            # each side can leave only ONE review per project
            models.UniqueConstraint(fields=['project', 'reviewer'], name='one_review_per_reviewer_per_project'),
            models.CheckConstraint(condition=Q(rating__gte=1) & Q(rating__lte=5), name='review_rating_1_to_5'),
        ]

    def __str__(self):
        return f'{self.reviewer.email} -> {self.reviewee.email}: {self.rating}'