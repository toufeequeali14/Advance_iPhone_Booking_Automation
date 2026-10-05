"""
User Configuration Schema
Defines all configurable parameters for iPhone automation tasks
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from enum import Enum


from dataclasses import dataclass
from typing import Optional

@dataclass
class ProxyConfig:
    server: str
    username: Optional[str] = None
    password: Optional[str] = None

    def to_playwright_dict(self) -> dict:
        """Converts proxy config into Playwright context parameter format."""
        proxy_dict = {"server": self.server}
        if self.username and self.password:
            proxy_dict["username"] = self.username
            proxy_dict["password"] = self.password
        return proxy_dict

# ===== ENUMS FOR VALIDATION =====

class ColorOption(str, Enum):
    # Standard / iPhone Duo colors
    STAR_WHITE = "starwhite"
    NIGHT_SKY = "nightsky"

    # iPhone 18 / Pro colors
    WHITE = "white"
    BLACK = "black"
    BLUE = "blue"
    GREEN = "green"
    BURGUNDY = "burgundy"
    GLACIER = "glacier"
    SILVER = "silver"

    # iPhone Air colors
    SKY_BLUE = "skyblue"
    CLOUD_WHITE = "cloudwhite"
    SPACE_BLACK = "spaceblack"
    LIGHT_GOLD = "lightgold"

class StorageOption(str, Enum):
    GB_128 = "128gb"
    GB_256 = "256gb"
    GB_512 = "512gb"
    TB_1 = "1tb"
    TB_2 = "2tb"


class TradeInOption(str, Enum):
    YES = "choose-tradeIn"
    NO = "choose-noTradeIn"


class AppleCareOption(str, Enum):
    YES = "acp"
    NO = "noapplecare"


class PhoneSize(str, Enum):
    INCH_5_4 = "5.4inch"
    INCH_6_1 = "6.1inch"
    INCH_6_3 = "6.3inch"  # iPhone 18 Pro
    INCH_6_5 = "6.5inch"
    INCH_6_9 = "6.9inch"  # iPhone 18 Pro Max
    INCH_7_6 = "7.6inch"  # iPhone Duo


# ===== DATACLASSES =====

@dataclass
class ShippingAddress:
    """Shipping address configuration"""
    firstName: str
    lastName: str
    street: str  # Street Name / District
    street2: str  # Room/Unit, Floor, Tower
    email: str
    mobilePhone: str
    isBusinessAddress: bool = True


@dataclass
class PaymentCard:
    """Credit card configuration"""
    cardNumber: str
    expiration: str  # MM/YY format
    cvv: str


@dataclass
class PhoneConfiguration:
    """iPhone configuration"""
    color: ColorOption
    storage: StorageOption
    quantity: int = 1
    size: Optional[PhoneSize] = None  # Optional, some products only have one size

    def __post_init__(self):
        """Validate phone configuration"""
        if self.quantity < 1:
            raise ValueError("Quantity must be at least 1")
        if self.quantity > 10:
            raise ValueError("Quantity cannot exceed 10")


@dataclass
class ProductOptions:
    """Product add-on options"""
    trade_in: TradeInOption = TradeInOption.NO
    applecare: AppleCareOption = AppleCareOption.NO
    trade_in_serial: Optional[str] = None  # If trade_in == YES, provide serial number


@dataclass
class TimingConfig:
    """Automation timing configuration"""
    input_delay_min: float = 0.5  # Seconds
    input_delay_max: float = 1.0  # Seconds
    navigation_timeout: int = 5000  # Milliseconds
    element_timeout: int = 10000  # Milliseconds
    max_retries: int = 3
    retry_backoff: float = 1.5  # Multiply delay by this on each retry


@dataclass
class UserTaskConfig:
    """Complete task configuration for a single iPhone order"""
    task_id: str
    target_product: str  # e.g., "iphoneduo", "iphone18pro"
    phone_config: PhoneConfiguration
    options: ProductOptions
    shipping_address: ShippingAddress
    payment: PaymentCard
    timing: TimingConfig = field(default_factory=TimingConfig)

    def validate(self):
        """Validate entire configuration"""
        errors = []

        # Validate task_id
        if not self.task_id or not isinstance(self.task_id, str):
            errors.append("task_id must be a non-empty string")

        # Validate target_product
        if not self.target_product or not isinstance(self.target_product, str):
            errors.append("target_product must be a non-empty string")

        # Validate phone_config
        try:
            if not isinstance(self.phone_config, PhoneConfiguration):
                errors.append("phone_config must be PhoneConfiguration instance")
        except ValueError as e:
            errors.append(f"phone_config validation failed: {str(e)}")

        # Validate options
        try:
            if not isinstance(self.options, ProductOptions):
                errors.append("options must be ProductOptions instance")
            if self.options.trade_in == TradeInOption.YES and not self.options.trade_in_serial:
                errors.append("trade_in_serial required when trade_in is YES")
        except ValueError as e:
            errors.append(f"options validation failed: {str(e)}")

        # Validate shipping address
        try:
            if not isinstance(self.shipping_address, ShippingAddress):
                errors.append("shipping_address must be ShippingAddress instance")
            if not all([
                self.shipping_address.firstName,
                self.shipping_address.lastName,
                self.shipping_address.street,
                self.shipping_address.email,
                self.shipping_address.mobilePhone
            ]):
                errors.append("All shipping address fields are required")
        except Exception as e:
            errors.append(f"shipping_address validation failed: {str(e)}")

        # Validate payment
        try:
            if not isinstance(self.payment, PaymentCard):
                errors.append("payment must be PaymentCard instance")
            if not all([self.payment.cardNumber, self.payment.expiration, self.payment.cvv]):
                errors.append("All payment fields are required")
            if not (len(self.payment.cardNumber) == 16 and self.payment.cardNumber.isdigit()):
                errors.append("Card number must be 16 digits")
        except Exception as e:
            errors.append(f"payment validation failed: {str(e)}")

        # Validate timing
        if self.timing.input_delay_min < 0 or self.timing.input_delay_max < 0:
            errors.append("Delay times cannot be negative")
        if self.timing.input_delay_min > self.timing.input_delay_max:
            errors.append("input_delay_min must be <= input_delay_max")

        if errors:
            raise ValueError(f"Configuration validation failed:\n" + "\n".join(errors))

        return True


# ===== EXAMPLE CONFIGURATION =====

EXAMPLE_TASK_CONFIG = UserTaskConfig(
    task_id="task_001",
    target_product="iphoneduo",
    phone_config=PhoneConfiguration(
        color=ColorOption.STAR_WHITE,
        storage=StorageOption.GB_256,
        quantity=1,
        size=PhoneSize.INCH_7_6
    ),
    options=ProductOptions(
        trade_in=TradeInOption.NO,
        applecare=AppleCareOption.NO,
        trade_in_serial=None
    ),
    shipping_address=ShippingAddress(
        firstName="John",
        lastName="Doe",
        street="123 Nathan Road",
        street2="Flat A, 10/F, Block 1",
        email="john.doe@example.com",
        mobilePhone="91234567",
        isBusinessAddress=True
    ),
    payment=PaymentCard(
        cardNumber="4111111111111111",
        expiration="12/28",
        cvv="123"
    ),
    timing=TimingConfig(
        input_delay_min=0.5,
        input_delay_max=1.0,
        navigation_timeout=5000,
        element_timeout=10000,
        max_retries=3,
        retry_backoff=1.5
    )
)

if __name__ == "__main__":
    # Test validation
    try:
        EXAMPLE_TASK_CONFIG.validate()
        print("✅ Configuration validation passed!")
        print(f"Task ID: {EXAMPLE_TASK_CONFIG.task_id}")
        print(f"Product: {EXAMPLE_TASK_CONFIG.target_product}")
        print(f"Color: {EXAMPLE_TASK_CONFIG.phone_config.color.value}")
        print(f"Storage: {EXAMPLE_TASK_CONFIG.phone_config.storage.value}")
    except ValueError as e:
        print(f"❌ Validation failed:\n{e}")












# """
# User Configuration Schema
# Defines all configurable parameters for iPhone automation tasks
# """
#
# from dataclasses import dataclass, field
# from typing import Dict, List, Optional
# from enum import Enum
#
# # ===== ENUMS FOR VALIDATION =====
#
# class ColorOption(str, Enum):
#     STAR_WHITE = "starwhite"
#     NIGHT_SKY = "nightsky"
#     LAVENDER = "lavender"
#     SAGE = "sage"
#     MIST_BLUE = "mistblue"
#     WHITE = "white"
#     BLACK = "black"
#     GLACIER = "glacier"
#     SILVER = "silver"
#     BURGUNDY = "burgundy"
#     SOFT_PINK = "softpink"
#     SKY_BLUE = "skyblue"
#     LIGHT_GOLD = "lightgold"
#     CLOUD_WHITE = "cloudwhite"
#     SPACE_BLACK = "spaceblack"
#
#
# class StorageOption(str, Enum):
#     GB_128 = "128gb"
#     GB_256 = "256gb"
#     GB_512 = "512gb"
#     TB_1 = "1tb"
#     TB_2 = "2tb"
#
#
# class TradeInOption(str, Enum):
#     YES = "choose-tradeIn"
#     NO = "choose-noTradeIn"
#
#
# class AppleCareOption(str, Enum):
#     YES = "acp"
#     NO = "noapplecare"
#
#
# class PhoneSize(str, Enum):
#     INCH_5_4 = "5.4inch"
#     INCH_6_1 = "6.1inch"
#     INCH_6_3 = "6.3inch"
#     INCH_6_5 = "6.5inch"
#     INCH_6_9 = "6.9inch"
#     INCH_7_6 = "7.6inch"  # iPhone Duo
#
#
# # ===== DATACLASSES =====
#
# @dataclass
# class ShippingAddress:
#     """Shipping address configuration"""
#     firstName: str
#     lastName: str
#     street: str  # Street Name / District
#     street2: str  # Room/Unit, Floor, Tower
#     email: str
#     mobilePhone: str
#     isBusinessAddress: bool = True
#
#
# @dataclass
# class PaymentCard:
#     """Credit card configuration"""
#     cardNumber: str
#     expiration: str  # MM/YY format
#     cvv: str
#
#
# @dataclass
# class PhoneConfiguration:
#     """iPhone configuration"""
#     color: ColorOption
#     storage: StorageOption
#     quantity: int = 1
#     size: Optional[PhoneSize] = None  # Optional, some products only have one size
#
#     def __post_init__(self):
#         """Validate phone configuration"""
#         if self.quantity < 1:
#             raise ValueError("Quantity must be at least 1")
#         if self.quantity > 10:
#             raise ValueError("Quantity cannot exceed 10")
#
#
# @dataclass
# class ProductOptions:
#     """Product add-on options"""
#     trade_in: TradeInOption = TradeInOption.NO
#     applecare: AppleCareOption = AppleCareOption.NO
#     trade_in_serial: Optional[str] = None  # If trade_in == YES, provide serial number
#
#
# @dataclass
# class TimingConfig:
#     """Automation timing configuration"""
#     input_delay_min: float = 0.5  # Seconds
#     input_delay_max: float = 1.0  # Seconds
#     navigation_timeout: int = 5000  # Milliseconds
#     element_timeout: int = 10000  # Milliseconds
#     max_retries: int = 3
#     retry_backoff: float = 1.5  # Multiply delay by this on each retry
#
#
# @dataclass
# class UserTaskConfig:
#     """Complete task configuration for a single iPhone order"""
#     task_id: str
#     target_product: str  # e.g., "iphoneduo", "iphone18pro"
#     phone_config: PhoneConfiguration
#     options: ProductOptions
#     shipping_address: ShippingAddress
#     payment: PaymentCard
#     timing: TimingConfig = field(default_factory=TimingConfig)
#
#     def validate(self):
#         """Validate entire configuration"""
#         errors = []
#
#         # Validate task_id
#         if not self.task_id or not isinstance(self.task_id, str):
#             errors.append("task_id must be a non-empty string")
#
#         # Validate target_product
#         if not self.target_product or not isinstance(self.target_product, str):
#             errors.append("target_product must be a non-empty string")
#
#         # Validate phone_config
#         try:
#             if not isinstance(self.phone_config, PhoneConfiguration):
#                 errors.append("phone_config must be PhoneConfiguration instance")
#         except ValueError as e:
#             errors.append(f"phone_config validation failed: {str(e)}")
#
#         # Validate options
#         try:
#             if not isinstance(self.options, ProductOptions):
#                 errors.append("options must be ProductOptions instance")
#             if self.options.trade_in == TradeInOption.YES and not self.options.trade_in_serial:
#                 errors.append("trade_in_serial required when trade_in is YES")
#         except ValueError as e:
#             errors.append(f"options validation failed: {str(e)}")
#
#         # Validate shipping address
#         try:
#             if not isinstance(self.shipping_address, ShippingAddress):
#                 errors.append("shipping_address must be ShippingAddress instance")
#             if not all([
#                 self.shipping_address.firstName,
#                 self.shipping_address.lastName,
#                 self.shipping_address.street,
#                 self.shipping_address.email,
#                 self.shipping_address.mobilePhone
#             ]):
#                 errors.append("All shipping address fields are required")
#         except Exception as e:
#             errors.append(f"shipping_address validation failed: {str(e)}")
#
#         # Validate payment
#         try:
#             if not isinstance(self.payment, PaymentCard):
#                 errors.append("payment must be PaymentCard instance")
#             if not all([self.payment.cardNumber, self.payment.expiration, self.payment.cvv]):
#                 errors.append("All payment fields are required")
#             if not (len(self.payment.cardNumber) == 16 and self.payment.cardNumber.isdigit()):
#                 errors.append("Card number must be 16 digits")
#         except Exception as e:
#             errors.append(f"payment validation failed: {str(e)}")
#
#         # Validate timing
#         if self.timing.input_delay_min < 0 or self.timing.input_delay_max < 0:
#             errors.append("Delay times cannot be negative")
#         if self.timing.input_delay_min > self.timing.input_delay_max:
#             errors.append("input_delay_min must be <= input_delay_max")
#
#         if errors:
#             raise ValueError(f"Configuration validation failed:\n" + "\n".join(errors))
#
#         return True
#
#
# # ===== EXAMPLE CONFIGURATION =====
# # ===== EXAMPLE CONFIGURATION =====
#
# EXAMPLE_TASK_CONFIG = UserTaskConfig(
#     task_id="task_001",
#     target_product="iphone18pro",
#     phone_config=PhoneConfiguration(
#         color=ColorOption.SPACE_BLACK,      # Corrected enum name (uppercase)
#         storage=StorageOption.GB_256,
#         quantity=1,
#         size=PhoneSize.INCH_6_3             # Corrected size for iPhone 18 Pro
#     ),
#     options=ProductOptions(
#         trade_in=TradeInOption.NO,
#         applecare=AppleCareOption.NO,
#         trade_in_serial=None
#     ),
#     shipping_address=ShippingAddress(
#         firstName="John",
#         lastName="Doe",
#         street="123 Nathan Road",
#         street2="Flat A, 10/F, Block 1",
#         email="john.doe@example.com",
#         mobilePhone="91234567",
#         isBusinessAddress=True
#     ),
#     payment=PaymentCard(
#         cardNumber="4111111111111111",
#         expiration="12/28",
#         cvv="123"
#     ),
#     timing=TimingConfig(
#         input_delay_min=0.5,
#         input_delay_max=1.0,
#         navigation_timeout=5000,
#         element_timeout=10000,
#         max_retries=3,
#         retry_backoff=1.5
#     )
# )
#
# if __name__ == "__main__":
#     # Test validation
#     try:
#         EXAMPLE_TASK_CONFIG.validate()
#         print("✅ Configuration validation passed!")
#         print(f"Task ID: {EXAMPLE_TASK_CONFIG.task_id}")
#         print(f"Product: {EXAMPLE_TASK_CONFIG.target_product}")
#         print(f"Color: {EXAMPLE_TASK_CONFIG.phone_config.color.value}")
#         print(f"Storage: {EXAMPLE_TASK_CONFIG.phone_config.storage.value}")
#     except ValueError as e:
#         print(f"❌ Validation failed:\n{e}")