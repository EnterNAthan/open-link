import pytest
from django.contrib.auth.models import User


@pytest.fixture(autouse=True)
def _fast_password_hashing(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def account(make_account):
    return make_account()


@pytest.fixture
def admin_user_account(db):
    return User.objects.create_superuser("nathan", password="a-long-test-password-42")


@pytest.fixture
def logged(client, admin_user_account, account):
    client.force_login(admin_user_account)
    return client
