import os
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from .models import Project, Proposal, Profile, Message, Submission, Review

class BootstrapMixin:
    """Adds Bootstrap's CSS class to every input so forms look nice."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
                field.widget.attrs['class'] = 'form-control'


class SignUpForm(BootstrapMixin, forms.Form):
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    email = forms.EmailField()
    password1 = forms.CharField(label='Password', widget=forms.PasswordInput)
    password2 = forms.CharField(label='Confirm password', widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('password1'), cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Passwords do not match.')
        if p1:
            try:
                validate_password(p1)
            except forms.ValidationError as e:
                self.add_error('password1', e)
        return cleaned


class LoginForm(BootstrapMixin, forms.Form):
    email = forms.EmailField()
    password = forms.CharField(widget=forms.PasswordInput)


class ProjectForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = ['title', 'description', 'pricing_type', 'budget', 'deadline', 'categories', 'skills']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 5}),
            'deadline': forms.DateInput(attrs={'type': 'date'}),
            'categories': forms.CheckboxSelectMultiple,
            'skills': forms.CheckboxSelectMultiple,
        }

    def clean_budget(self):
        budget = self.cleaned_data.get('budget')
        if budget is None or budget <= 0:
            raise forms.ValidationError('Budget must be a positive number.')
        return budget


class ProposalForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Proposal
        fields = ['proposed_amount', 'estimated_days', 'estimated_hours', 'cover_letter']
        widgets = {'cover_letter': forms.Textarea(attrs={'rows': 5})}
        labels = {'estimated_days': 'Estimated delivery time (days)'}

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        if project and project.pricing_type == 'Hourly':
            self.fields['proposed_amount'].label = 'Proposed hourly rate'
            self.fields['estimated_hours'].required = True
        else:
            self.fields['proposed_amount'].label = 'Proposed amount (fixed price)'
            del self.fields['estimated_hours']   # not needed for fixed projects

    def clean_proposed_amount(self):
        amount = self.cleaned_data.get('proposed_amount')
        if amount is None or amount <= 0:
            raise forms.ValidationError('Amount must be a positive number.')
        return amount


class UserNameForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name']


class ProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['title', 'bio', 'location', 'skills']
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 4}),
            'skills': forms.CheckboxSelectMultiple,
        }


class MessageForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Message
        fields = ['body']
        widgets = {'body': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Write a message...'})}
        labels = {'body': ''}


class SubmissionForm(BootstrapMixin, forms.ModelForm):
    ALLOWED_EXTENSIONS = ('.pdf', '.zip', '.png', '.jpg', '.jpeg', '.docx', '.txt')
    MAX_SIZE = 5 * 1024 * 1024   # 5 MB

    class Meta:
        model = Submission
        fields = ['description', 'link', 'file']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}
        labels = {
            'description': 'Description of the work done',
            'link': 'Link to the result (optional if you upload a file)',
            'file': 'Result file (optional if you add a link) - pdf, zip, png, jpg, docx, txt, max 5 MB',
        }

    def clean_file(self):
        f = self.cleaned_data.get('file')
        if f:
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in self.ALLOWED_EXTENSIONS:
                raise forms.ValidationError('This file type is not allowed.')
            if f.size > self.MAX_SIZE:
                raise forms.ValidationError('The file is larger than 5 MB.')
        return f

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('link') and not cleaned.get('file'):
            raise forms.ValidationError('Please provide a link or upload a file.')
        return cleaned


class ReviewForm(BootstrapMixin, forms.ModelForm):
    rating = forms.TypedChoiceField(
        choices=[(i, f'{i} / 5') for i in range(1, 6)], coerce=int, label='Rating')

    class Meta:
        model = Review
        fields = ['rating', 'comment']
        widgets = {'comment': forms.Textarea(attrs={'rows': 3})}
        labels = {'comment': 'Your feedback'}        