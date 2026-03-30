"""Asset detection for Section 179 and depreciation."""

from decimal import Decimal
from datetime import date
from typing import Optional

from tax_agent.config import DE_MINIMIS_THRESHOLD, SECTION_179_LIMIT
from tax_agent.models import Transaction, TaxContext
from tax_agent.models.transactions import Asset, AssetType, DepreciationMethod


def detect_assets(ctx: TaxContext) -> list[Asset]:
    """
    Detect potential depreciable assets from transactions.

    Flags items over $2,500 as potential Section 179 assets.

    Args:
        ctx: TaxContext with transactions

    Returns:
        List of detected Asset objects
    """
    assets = []

    for tx in ctx.transactions:
        # Only consider expense transactions
        amount = abs(tx.amount)

        if amount > DE_MINIMIS_THRESHOLD:
            if _looks_like_asset(tx):
                asset = _create_asset_from_transaction(tx)
                assets.append(asset)
                tx.asset_flag = True

    return assets


def _looks_like_asset(tx: Transaction) -> bool:
    """
    Determine if a transaction looks like an asset purchase.

    Args:
        tx: Transaction to evaluate

    Returns:
        True if transaction appears to be an asset purchase
    """
    description = tx.description.lower()
    category = tx.category.lower()
    combined = f"{description} {category}"

    # Asset keywords
    asset_keywords = [
        "computer", "laptop", "desktop", "macbook", "imac",
        "monitor", "display", "screen",
        "server", "equipment",
        "furniture", "desk", "chair", "table",
        "vehicle", "car", "truck", "van",
        "machinery", "machine", "tool",
        "camera", "lens", "audio", "video",
        "printer", "scanner",
        "phone", "iphone", "android",
        "tablet", "ipad",
        "appliance",
        "hvac", "air condition",
        "fixture",
    ]

    for keyword in asset_keywords:
        if keyword in combined:
            return True

    # Check category for asset-related terms
    asset_categories = [
        "equipment", "furniture", "computer", "vehicle",
        "machinery", "fixed asset", "capital",
    ]

    for cat in asset_categories:
        if cat in category:
            return True

    return False


def _determine_asset_type(description: str, category: str) -> AssetType:
    """Determine the type of asset from description."""
    text = f"{description} {category}".lower()

    if any(kw in text for kw in ["computer", "laptop", "desktop", "mac", "pc", "server"]):
        return AssetType.COMPUTER

    if any(kw in text for kw in ["furniture", "desk", "chair", "table", "cabinet"]):
        return AssetType.FURNITURE

    if any(kw in text for kw in ["vehicle", "car", "truck", "van", "auto"]):
        return AssetType.VEHICLE

    if any(kw in text for kw in ["software", "license", "subscription"]):
        return AssetType.SOFTWARE

    if any(kw in text for kw in ["improvement", "renovation", "construction"]):
        return AssetType.BUILDING_IMPROVEMENT

    if any(kw in text for kw in ["equipment", "machinery", "tool", "machine"]):
        return AssetType.EQUIPMENT

    return AssetType.OTHER


def _get_recovery_period(asset_type: AssetType) -> int:
    """Get MACRS recovery period for asset type."""
    recovery_periods = {
        AssetType.COMPUTER: 5,
        AssetType.EQUIPMENT: 7,
        AssetType.FURNITURE: 7,
        AssetType.VEHICLE: 5,
        AssetType.SOFTWARE: 3,
        AssetType.BUILDING_IMPROVEMENT: 15,
        AssetType.OTHER: 7,
    }
    return recovery_periods.get(asset_type, 7)


def _create_asset_from_transaction(tx: Transaction) -> Asset:
    """Create an Asset object from a transaction."""
    asset_type = _determine_asset_type(tx.description, tx.category)
    recovery_period = _get_recovery_period(asset_type)

    asset = Asset(
        description=tx.description,
        amount=abs(tx.amount),
        purchase_date=tx.date or date.today(),
        asset_type=asset_type,
        entity=tx.entity,
        recovery_period=recovery_period,
        source_file=tx.source_file,
    )

    # Determine depreciation method
    if asset.amount <= DE_MINIMIS_THRESHOLD:
        asset.depreciation_method = DepreciationMethod.DE_MINIMIS
    else:
        asset.depreciation_method = DepreciationMethod.SECTION_179
        asset.needs_review = True
        asset.review_reason = (
            f"Asset over ${DE_MINIMIS_THRESHOLD:,.0f} - "
            "confirm Section 179 election"
        )

    return asset


def calculate_section_179(
    asset: Asset,
    remaining_limit: Optional[Decimal] = None
) -> Decimal:
    """
    Calculate Section 179 deduction for an asset.

    Args:
        asset: Asset to calculate deduction for
        remaining_limit: Remaining Section 179 limit for the year

    Returns:
        Section 179 deduction amount
    """
    if remaining_limit is None:
        remaining_limit = SECTION_179_LIMIT

    if asset.depreciation_method != DepreciationMethod.SECTION_179:
        return Decimal("0")

    # Section 179 allows full deduction up to limit
    deduction = min(asset.amount, remaining_limit)
    asset.section_179_deduction = deduction

    return deduction


def calculate_depreciation(
    asset: Asset,
    tax_year: int = 2025,
    convention: str = "half_year"
) -> Decimal:
    """
    Calculate MACRS depreciation for an asset.

    Args:
        asset: Asset to depreciate
        tax_year: Tax year for calculation
        convention: MACRS convention (half_year or mid_quarter)

    Returns:
        Depreciation amount for the year
    """
    if asset.depreciation_method in [
        DepreciationMethod.SECTION_179,
        DepreciationMethod.DE_MINIMIS
    ]:
        # Already fully expensed
        return Decimal("0")

    # MACRS depreciation rates (simplified)
    # Using 200% declining balance switching to straight-line
    macrs_rates = {
        3: [Decimal("0.3333"), Decimal("0.4445"), Decimal("0.1481"), Decimal("0.0741")],
        5: [Decimal("0.20"), Decimal("0.32"), Decimal("0.192"), Decimal("0.1152"),
            Decimal("0.1152"), Decimal("0.0576")],
        7: [Decimal("0.1429"), Decimal("0.2449"), Decimal("0.1749"), Decimal("0.1249"),
            Decimal("0.0893"), Decimal("0.0892"), Decimal("0.0893"), Decimal("0.0446")],
        15: [Decimal("0.05"), Decimal("0.095"), Decimal("0.0855"), Decimal("0.077"),
             Decimal("0.0693"), Decimal("0.0623"), Decimal("0.0590"), Decimal("0.0590"),
             Decimal("0.0591"), Decimal("0.0590"), Decimal("0.0591"), Decimal("0.0590"),
             Decimal("0.0591"), Decimal("0.0590"), Decimal("0.0591"), Decimal("0.0295")],
    }

    recovery = asset.recovery_period
    if recovery not in macrs_rates:
        recovery = 7  # Default

    rates = macrs_rates[recovery]

    # Calculate years since purchase
    if asset.purchase_date:
        purchase_year = asset.purchase_date.year
        year_index = tax_year - purchase_year
    else:
        year_index = 0

    if year_index < 0 or year_index >= len(rates):
        return Decimal("0")

    # Calculate depreciation
    basis = asset.amount - asset.section_179_deduction
    depreciation = basis * rates[year_index]

    asset.current_year_depreciation = depreciation
    asset.accumulated_depreciation += depreciation

    return depreciation


def total_section_179_used(assets: list[Asset]) -> Decimal:
    """Calculate total Section 179 deduction used."""
    return sum(
        (a.section_179_deduction for a in assets),
        Decimal("0")
    )


def get_assets_needing_review(assets: list[Asset]) -> list[Asset]:
    """Get assets flagged for manual review."""
    return [a for a in assets if a.needs_review]


def check_section_179_limit(
    assets: list[Asset],
    limit: Decimal = SECTION_179_LIMIT
) -> dict:
    """
    Check if Section 179 elections exceed the limit.

    Args:
        assets: List of assets
        limit: Section 179 limit

    Returns:
        Dictionary with limit status and recommendation
    """
    total_179 = total_section_179_used(assets)

    return {
        "total_elected": total_179,
        "limit": limit,
        "remaining": max(Decimal("0"), limit - total_179),
        "over_limit": total_179 > limit,
        "excess": max(Decimal("0"), total_179 - limit),
    }
