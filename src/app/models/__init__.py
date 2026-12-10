"""Database models; importing this package registers every table."""

from app.models.base import Base
from app.models.complaints import Complaint, ComplaintPhoto, ComplaintStatusChange
from app.models.email_change import EmailChangeRequest
from app.models.email_verification import EmailVerificationCode
from app.models.installment_payments import InstallmentPayment
from app.models.installments import InstallmentRequest
from app.models.login_failure import LoginFailure
from app.models.managers import Manager
from app.models.notifications import Notification, NotificationSetting
from app.models.password_reset import PasswordResetToken
from app.models.payment_patterns import PaymentPatternSummary
from app.models.properties import ManagerAssignment, Property
from app.models.rent_bills import RentBill, RentBillReceipt, RentBillStatusChange
from app.models.rooms import Room
from app.models.subscriptions import (
    ScheduledDowngrade,
    Subscription,
    SubscriptionOrder,
)
from app.models.tenants import EmergencyContact, Invitation, Lease, Tenant
from app.models.users import UsedRefreshToken, UserAccount, UserSession

__all__ = [
    "Base",
    "Complaint",
    "ComplaintPhoto",
    "ComplaintStatusChange",
    "EmailChangeRequest",
    "EmailVerificationCode",
    "EmergencyContact",
    "InstallmentPayment",
    "InstallmentRequest",
    "Invitation",
    "Lease",
    "LoginFailure",
    "Manager",
    "ManagerAssignment",
    "Notification",
    "NotificationSetting",
    "PasswordResetToken",
    "PaymentPatternSummary",
    "Property",
    "RentBill",
    "RentBillReceipt",
    "RentBillStatusChange",
    "Room",
    "ScheduledDowngrade",
    "Subscription",
    "SubscriptionOrder",
    "Tenant",
    "UsedRefreshToken",
    "UserAccount",
    "UserSession",
]
