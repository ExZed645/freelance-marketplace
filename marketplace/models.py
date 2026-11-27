from decimal import Decimal
from django.db import models
from django.db.models import Q
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator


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
        ('Completed', 'Completed'), ('Cancelled', 'Cancelled'),
    ]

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