"""
Offline validation of the screening engine logic using illustrative,
manually-entered reference figures. These numbers are APPROXIMATE
ballpark figures for well-known companies, used only to prove the
engine's filter logic and verdict/purification math behave correctly.
They are NOT live-fetched, NOT audited, and NOT for actual investment
screening -- see edgar_fetcher.py for the real data path.
"""

from screener import HalalScreener, BusinessActivity, FinancialData

screener = HalalScreener()

cases = [
    # (ticker, name, business_activity, financial_data)
    (
        "TECHCO", "Illustrative Tech Company (low debt, clean business)",
        BusinessActivity(
            sector="technology",
            primary_business="Consumer hardware and software",
            involves_prohibited=False,
            prohibited_revenue_pct=0.0,
        ),
        FinancialData(
            market_cap=3_000_000,       # $3T illustrative
            total_debt=100_000,         # ~3.3% of mcap
            cash_and_interest_bearing_securities=160_000,  # ~5.3%
            accounts_receivable=60_000,  # ~2%
            total_assets=350_000,
            illiquid_assets=180_000,     # ~51% of total assets -> passes tradability
            total_revenue=380_000,
            non_compliant_income=3_800,  # ~1% interest income -> small purification
            shares_outstanding=15_500,
            annual_dividend_per_share=1.00,
        ),
    ),
    (
        "BANKCO", "Illustrative Conventional Bank",
        BusinessActivity(
            sector="conventional_banking",
            primary_business="Retail and commercial banking, interest-based lending",
            involves_prohibited=True,
            prohibited_revenue_pct=85.0,
        ),
        FinancialData(
            market_cap=450_000,
            total_debt=300_000,
            cash_and_interest_bearing_securities=500_000,
            accounts_receivable=200_000,
            total_assets=3_200_000,
            illiquid_assets=60_000,
            total_revenue=150_000,
            non_compliant_income=120_000,
            shares_outstanding=2_800,
            annual_dividend_per_share=4.00,
        ),
    ),
    (
        "ENERGYCO", "Illustrative Energy/Industrial Company (borderline debt)",
        BusinessActivity(
            sector="energy",
            primary_business="Oil & gas exploration and refining",
            involves_prohibited=False,
            prohibited_revenue_pct=0.0,
        ),
        FinancialData(
            market_cap=400_000,
            total_debt=145_000,   # ~36% -> fails debt ratio
            cash_and_interest_bearing_securities=30_000,
            accounts_receivable=25_000,
            total_assets=380_000,
            illiquid_assets=290_000,  # heavy tangible assets -> passes tradability
            total_revenue=300_000,
            non_compliant_income=2_000,
            shares_outstanding=4_200,
            annual_dividend_per_share=3.80,
        ),
    ),
    (
        "SHELLCO", "Illustrative Cash-Shell / Holding Company (fails tradability)",
        BusinessActivity(
            sector="investment_holding",
            primary_business="Passive investment holding company",
            involves_prohibited=False,
            prohibited_revenue_pct=0.0,
        ),
        FinancialData(
            market_cap=50_000,
            total_debt=2_000,
            cash_and_interest_bearing_securities=35_000,
            accounts_receivable=5_000,
            total_assets=42_000,
            illiquid_assets=4_000,   # ~9.5% of total assets -> fails tradability
            total_revenue=6_000,
            non_compliant_income=1_800,
            shares_outstanding=1_000,
            annual_dividend_per_share=0.50,
        ),
    ),
]

for ticker, name, ba, fd in cases:
    result = screener.screen_stock(ticker, name, ba, fd)
    print(result)
