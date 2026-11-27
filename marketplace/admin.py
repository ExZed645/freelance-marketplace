from django.contrib import admin
from .models import Category, Skill, Profile, Project, Proposal

admin.site.register(Category)
admin.site.register(Skill)
admin.site.register(Profile)
admin.site.register(Project)
admin.site.register(Proposal)