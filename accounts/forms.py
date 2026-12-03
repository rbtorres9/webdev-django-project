from django import forms
from django.contrib.auth.forms import UserCreationForm

# get_user_model returns whatever model AUTH_USER_MODEL names, so here that’s accounts.User
from django.contrib.auth import get_user_model
User = get_user_model()

# Extending/Inheriting Django's built in user creation form
class RegisterForm(UserCreationForm):


    # Extends/inherits django's built in Meta for this class
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

class SettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email