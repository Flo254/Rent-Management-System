from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm
from .models import Property, Unit, PropertyImage, Tenancy, Booking, Payment, DepositTransaction, MaintenanceRequest, ServiceProvider


class LoginForm(AuthenticationForm):
    """Accepts username OR email via the custom auth backend."""

    username = forms.CharField(
        label='Username or Email',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter username or email',
            'autofocus': True,
            'autocomplete': 'username',
        }),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter password',
            'autocomplete': 'current-password',
        }),
    )


class RegistrationForm(forms.ModelForm):
    """Creates a User + sets role/phone on the auto-created UserProfile."""

    password1 = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )
    password2 = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )
    role = forms.ChoiceField(
        label='I am a',
        choices=[
            ('TENANT', 'Tenant — looking for a rental'),
            ('LANDLORD', 'Landlord — listing properties'),
        ],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    phone = forms.CharField(
        label='Phone (optional)',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('A user with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError('Passwords do not match.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
            profile = user.profile
            profile.role = self.cleaned_data['role']
            profile.phone = self.cleaned_data.get('phone', '')
            profile.save()
        return user


class ProfileForm(forms.Form):
    """
    Edits both the User (name, email) and the UserProfile (phone, county).
    Deliberately does NOT allow changing username, role, or password
    from this form — those are separate operations.
    """

    first_name = forms.CharField(
        label='First name',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    last_name = forms.CharField(
        label='Last name',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        label='Email',
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        label='Phone',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    county = forms.CharField(
        label='County',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    profile_photo = forms.ImageField(
        label='Profile photo',
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user and not self.is_bound:
            self.initial = {
                'first_name': user.first_name,
                'last_name': user.last_name,
                'email': user.email,
                'phone': getattr(getattr(user, 'profile', None), 'phone', ''),
                'county': getattr(getattr(user, 'profile', None), 'county', ''),
            }

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.user:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError('This email is already in use.')
        return email

    def save(self):
        """Save the User fields and the UserProfile fields."""
        u = self.user
        u.first_name = self.cleaned_data['first_name']
        u.last_name = self.cleaned_data['last_name']
        u.email = self.cleaned_data['email']
        u.save()

        profile = u.profile
        profile.phone = self.cleaned_data.get('phone', '')
        profile.county = self.cleaned_data.get('county', '')
        if self.cleaned_data.get('profile_photo'):
            profile.profile_photo = self.cleaned_data['profile_photo']
        profile.save()
        return u


class BootstrapModelFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css = 'form-check-input' if isinstance(field.widget, forms.CheckboxInput) else 'form-control'
            field.widget.attrs.setdefault('class', css)


class PropertyForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = Property
        fields = ['name', 'description', 'county', 'town', 'location', 'directions', 'map_location', 'caretaker_contact', 'is_published']


class UnitForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = Unit
        fields = ['unit_number', 'floor', 'unit_type', 'monthly_rent', 'deposit_required', 'is_occupied', 'is_self_contained', 'description', 'availability_date']
        widgets = {'availability_date': forms.DateInput(attrs={'type': 'date'})}


class PropertyImageForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = PropertyImage
        fields = ['image', 'video', 'is_primary']
        widgets = {
            'image': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
            'video': forms.URLInput(attrs={'placeholder': 'Optional property video URL'}),
        }


class TenancyForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = Tenancy
        fields = ['tenant', 'unit', 'start_date', 'end_date', 'monthly_rent', 'status']
        labels = {'end_date': 'Planned end date (optional)'}
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }


class BookingForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = Booking
        fields = ['unit', 'requested_viewing_date', 'message']
        widgets = {'requested_viewing_date': forms.DateInput(attrs={'type': 'date'})}


class ManualPaymentForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['amount', 'method', 'reference']


class DepositDeductionForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = DepositTransaction
        fields = ['amount', 'reason', 'evidence']


class MaintenanceForm(BootstrapModelFormMixin, forms.ModelForm):
    class Meta:
        model = MaintenanceRequest
        fields = ['service_provider', 'category', 'description', 'photo', 'priority']


class ServiceProviderForm(BootstrapModelFormMixin, forms.ModelForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = ServiceProvider
        fields = ['name', 'category', 'phone', 'email', 'notes']
