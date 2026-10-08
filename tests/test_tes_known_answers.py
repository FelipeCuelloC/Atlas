"""Known-answer tests for the TES analytics (independent reviewer, role R).

Every expected number below was derived by hand from first principles and checked with a
separate arithmetic script that never imports the package under test. The only source used for
names, signatures and units is ``docs/contracts/tes_artifacts.md``.

Conventions assumed from the contract (each one is listed as an open question in
``docs/reviews/tes_math_review.md``):

* rates, coupons and yields are decimals inside Python; prices are per 100 of face value;
* yields are effective annual whatever the coupon frequency: PV = sum CF_t (1 + y)^-t;
* a bond with ``frequency=f`` pays ``100 * coupon / f`` every ``1/f`` years counted backwards
  from maturity, plus 100 at maturity;
* accrued interest is linear in the elapsed fraction of the current coupon period;
* risk measures are computed on the dirty price.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from atlas_finance.fixed_income.analytics.bonds import (
    cashflows,
    price_from_curve,
    price_from_yield,
    risk,
    yield_from_price,
)
from atlas_finance.fixed_income.analytics.conventions import (
    discount_factor,
    load_conventions,
    rate_from_discount_factor,
)
from atlas_finance.fixed_income.analytics.curve import (
    forward_rate,
    interp_zero,
    ns_fit_exact,
    ns_zero,
    par_yield,
)
from atlas_finance.fixed_income.analytics.metrics import breakeven, real_rate
from atlas_finance.fixed_income.analytics.scenarios import apply_shock
from atlas_finance.fixed_income.analytics.stats import pca, percentile_rank, zscore

TENORS = (1.0, 5.0, 10.0)
COP = (0.1242, 0.1290, 0.1306)  # nominal nodes of the contract example, as decimals
UVR = (0.0499, 0.0648, 0.0664)  # real nodes of the contract example, as decimals


def _nonzero(flows):
    """Sorted cash flows without zero-amount rows (a zero may or may not list empty coupons)."""
    return sorted((float(t), float(cf)) for t, cf in flows if abs(cf) > 1e-12)


def _bump_tolerance(convexity: float, dirty: float) -> float:
    """Largest legitimate gap between a 1 bp finite difference and the analytic DV01.

    Taylor: P(y -+ h) - P(y) = +-h D_mod P + h^2 C P / 2 + O(h^3), with h = 1e-4. A one-sided
    bump therefore differs from DV01 = D_mod P h by h^2 C P / 2 = 0.5e-8 C P; a central
    difference only by O(h^3). Allowing 10 % over that bound accepts up, down or central
    bumps and still rejects any error of relative size above ~C h / (2 D) (about 0.03 % for
    the 5y zero), which is far below the size of a wrong formula.
    """
    return 1.1 * 0.5e-8 * convexity * dirty + 1e-10


# --------------------------------------------------------------------------------------
# 0. Conventions file
# --------------------------------------------------------------------------------------


def test_load_conventions_matches_contract_defaults():
    # The contract reproduces config/tes_conventions.json literally.
    conv = load_conventions()
    assert conv.zero_compounding == "effective_annual"
    assert conv.policy_rate_convention == "effective_annual"
    assert conv.yield_convention == "effective_annual"
    assert conv.coupon_frequency == 1
    assert conv.day_count == "365_no_leap"
    assert conv.ns_tau_years == pytest.approx(2.0, abs=0.0)
    assert tuple(conv.ns_tau_grid_years) == (1.0, 2.0, 3.0)
    assert conv.stale_business_days == 5
    assert conv.verified is False


# --------------------------------------------------------------------------------------
# 1. Discount factors
# --------------------------------------------------------------------------------------


def test_discount_factor_effective_annual_known_values():
    # DF = (1 + r)^-t. 1.1^5 = 1.61051 exactly, so DF(10 %, 5) = 1 / 1.61051.
    assert discount_factor(0.10, 5.0) == pytest.approx(1.0 / 1.61051, rel=1e-13)
    assert discount_factor(0.10, 5.0) == pytest.approx(0.620921323059155, rel=1e-13)
    # Fractional time: DF(10 %, 0.5) = 1 / sqrt(1.1).
    assert discount_factor(0.10, 0.5) == pytest.approx(1.0 / math.sqrt(1.1), rel=1e-13)
    # t = 0 pays today.
    assert discount_factor(0.10, 0.0) == pytest.approx(1.0, abs=1e-15)
    # Explicit keyword gives the same as the default.
    assert discount_factor(0.10, 5.0, "effective_annual") == pytest.approx(
        discount_factor(0.10, 5.0), rel=1e-15
    )


def test_discount_factor_continuous_known_values():
    # DF = exp(-r t). r t = 0.10 * 5 = 0.5, exp(-0.5) = 0.6065306597126334.
    assert discount_factor(0.10, 5.0, "continuous") == pytest.approx(0.6065306597126334, rel=1e-13)
    # The two compoundings are linked by r_c = ln(1 + r_e).
    assert discount_factor(math.log(1.1), 5.0, "continuous") == pytest.approx(
        discount_factor(0.10, 5.0), rel=1e-13
    )


@pytest.mark.parametrize("compounding", ["effective_annual", "continuous"])
@pytest.mark.parametrize("rate", [0.0, 0.0499, 0.10, 0.1306])
@pytest.mark.parametrize("years", [0.25, 1.0, 4.5, 10.0])
def test_rate_discount_factor_round_trip(compounding, rate, years):
    # rate_from_discount_factor is the inverse of discount_factor in its first argument:
    # r = DF^(-1/t) - 1 (effective) or r = -ln(DF) / t (continuous).
    df = discount_factor(rate, years, compounding)
    assert 0.0 < df <= 1.0
    assert rate_from_discount_factor(df, years, compounding) == pytest.approx(rate, abs=1e-12)


def test_rate_from_discount_factor_known_values():
    # DF = 0.5 over 10 years: r_e = 2^(1/10) - 1 = 0.0717734625362931,
    # r_c = ln(2) / 10 = 0.0693147180559945.
    assert rate_from_discount_factor(0.5, 10.0) == pytest.approx(0.0717734625362931, abs=1e-13)
    assert rate_from_discount_factor(0.5, 10.0, "continuous") == pytest.approx(
        0.0693147180559945, abs=1e-13
    )


# --------------------------------------------------------------------------------------
# 2. Zero-coupon bond, 5y at 10 % effective annual
# --------------------------------------------------------------------------------------


def test_zero_coupon_cashflow_is_single_redemption():
    assert _nonzero(cashflows(0.0, 5.0)) == [(pytest.approx(5.0, abs=1e-12), pytest.approx(100.0))]


def test_zero_coupon_price():
    # P = 100 / 1.1^5 = 100 / 1.61051 = 62.0921323059155. No coupon, so nothing accrues.
    price = price_from_yield(0.0, 5.0, 0.10)
    assert price["dirty"] == pytest.approx(62.0921323059155, abs=1e-10)
    assert price["clean"] == pytest.approx(62.0921323059155, abs=1e-10)
    assert price["accrued"] == pytest.approx(0.0, abs=1e-12)


def test_zero_coupon_risk():
    # Single flow at T = 5:
    #   Macaulay   = T                    = 5
    #   modified   = T / (1 + y)          = 5 / 1.1          = 4.545454545454545
    #   convexity  = T (T + 1) / (1+y)^2  = 30 / 1.21        = 24.793388429752067
    #   DV01       = modified * P / 10000 = 4.5454.. * 62.0921.. / 1e4 = 0.02822369650268886
    out = risk(0.0, 5.0, 0.10)
    assert out["macaulay"] == pytest.approx(5.0, abs=1e-10)
    assert out["modified"] == pytest.approx(5.0 / 1.1, abs=1e-10)
    assert out["convexity"] == pytest.approx(30.0 / 1.21, abs=1e-9)
    assert out["dv01"] == pytest.approx(0.02822369650268886, abs=1e-12)


def test_zero_coupon_dv01_bump_agrees_with_analytic():
    # Bound: 1.1 * 0.5e-8 * C * P = 1.1 * 0.5e-8 * 24.7934 * 62.0921 = 8.5e-6 (0.03 % of DV01).
    out = risk(0.0, 5.0, 0.10)
    assert out["dv01_bump"] > 0.0
    assert out["dv01_bump"] == pytest.approx(
        0.02822369650268886, abs=_bump_tolerance(30.0 / 1.21, 62.0921323059155)
    )


# --------------------------------------------------------------------------------------
# 3. 5y 10 % annual coupon at 10 %, on a coupon date
# --------------------------------------------------------------------------------------


def test_annual_cashflows_on_coupon_date():
    # Coupons of 100 * 0.10 = 10 at t = 1..5, redemption of 100 added at t = 5.
    flows = _nonzero(cashflows(0.10, 5.0))
    expected = [(1.0, 10.0), (2.0, 10.0), (3.0, 10.0), (4.0, 10.0), (5.0, 110.0)]
    assert len(flows) == len(expected)
    for (t, cf), (t_exp, cf_exp) in zip(flows, expected, strict=True):
        assert t == pytest.approx(t_exp, abs=1e-12)
        assert cf == pytest.approx(cf_exp, abs=1e-12)


def test_par_bond_prices_at_exactly_100():
    # c = y: P = 100 c a_n + 100 v^n with a_n = (1 - v^n) / y, so P = 100 (1 - v^n) + 100 v^n = 100.
    price = price_from_yield(0.10, 5.0, 0.10)
    assert price["dirty"] == pytest.approx(100.0, abs=1e-10)
    assert price["clean"] == pytest.approx(100.0, abs=1e-10)
    assert price["accrued"] == pytest.approx(0.0, abs=1e-12)


def test_par_bond_risk():
    # Par bond on a coupon date: Macaulay = (1 + y) / y * (1 - (1 + y)^-n)
    #   = 11 * (1 - 1 / 1.61051) = 4.169865446349293
    # modified = Macaulay / 1.1 = 3.7907867694084483  (= annuity factor a_5 at 10 %)
    # convexity = [sum_{t=1..5} t (t+1) CF_t 1.1^-(t+2)] / 100, CF = 10, 10, 10, 10, 110
    #   = (2*10/1.1^3 + 6*10/1.1^4 + 12*10/1.1^5 + 20*10/1.1^6 + 30*110/1.1^7) / 100
    #   = 19.368342382791216
    # DV01 = 3.7907867694084483 * 100 / 1e4 = 0.037907867694084475
    out = risk(0.10, 5.0, 0.10)
    macaulay = 1.1 / 0.1 * (1.0 - 1.1**-5)
    convexity = (
        2 * 10 / 1.1**3 + 6 * 10 / 1.1**4 + 12 * 10 / 1.1**5 + 20 * 10 / 1.1**6 + 30 * 110 / 1.1**7
    ) / 100.0
    assert macaulay == pytest.approx(4.169865446349293, abs=1e-12)
    assert convexity == pytest.approx(19.368342382791216, abs=1e-12)
    assert out["macaulay"] == pytest.approx(4.169865446349293, abs=1e-9)
    assert out["modified"] == pytest.approx(3.7907867694084483, abs=1e-9)
    assert out["convexity"] == pytest.approx(19.368342382791216, abs=1e-8)
    assert out["dv01"] == pytest.approx(0.037907867694084475, abs=1e-11)
    assert out["dv01_bump"] == pytest.approx(
        0.037907867694084475, abs=_bump_tolerance(19.368342382791216, 100.0)
    )


# --------------------------------------------------------------------------------------
# 4. Discount and premium bonds, 10y at 10 %
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("coupon", "price", "macaulay", "modified", "convexity", "dv01"),
    [
        # 8 % coupon: P = sum_{t=1..10} 8 / 1.1^t + 100 / 1.1^10
        #           = 8 * (1 - 1.1^-10) / 0.1 + 100 * 1.1^-10 = 87.71086578859058
        # Macaulay = sum t CF_t 1.1^-t / P = 7.043945554899372, modified = Mac / 1.1,
        # convexity = sum t (t+1) CF_t 1.1^-(t+2) / P, DV01 = modified * P / 1e4.
        (
            0.08,
            87.71086578859058,
            7.043945554899372,
            6.403586868090337,
            56.14347472361351,
            0.056166414835265265,
        ),
        # 12 % coupon: P = 12 * (1 - 1.1^-10) / 0.1 + 100 * 1.1^-10 = 112.2891342114093
        # (the two prices are symmetric around 100: 100 -+ 2 * a_10, a_10 = 6.14456710570468).
        (
            0.12,
            112.2891342114093,
            6.536466820424863,
            5.942242564022602,
            50.175110056219175,
            0.0667249272788283,
        ),
    ],
)
def test_discount_and_premium_bonds(coupon, price, macaulay, modified, convexity, dv01):
    cpn = 100.0 * coupon
    summed = sum(cpn / 1.1**t for t in range(1, 11)) + 100.0 / 1.1**10
    assert summed == pytest.approx(price, abs=1e-10)  # the literal is the explicit sum

    out = price_from_yield(coupon, 10.0, 0.10)
    assert out["dirty"] == pytest.approx(price, abs=1e-9)
    assert out["clean"] == pytest.approx(price, abs=1e-9)
    assert out["accrued"] == pytest.approx(0.0, abs=1e-12)

    r = risk(coupon, 10.0, 0.10)
    assert r["macaulay"] == pytest.approx(macaulay, abs=1e-9)
    assert r["modified"] == pytest.approx(modified, abs=1e-9)
    assert r["convexity"] == pytest.approx(convexity, abs=1e-8)
    assert r["dv01"] == pytest.approx(dv01, abs=1e-11)
    assert r["dv01_bump"] == pytest.approx(dv01, abs=_bump_tolerance(convexity, price))


def test_premium_discount_ordering():
    # Lower coupon => longer duration; price is decreasing in yield.
    assert risk(0.08, 10.0, 0.10)["macaulay"] > risk(0.12, 10.0, 0.10)["macaulay"]
    assert price_from_yield(0.08, 10.0, 0.11)["dirty"] < price_from_yield(0.08, 10.0, 0.10)["dirty"]


# --------------------------------------------------------------------------------------
# 5. Off-coupon-date: 4.5 years to maturity, annual 10 % coupon at 10 %
# --------------------------------------------------------------------------------------


def test_off_coupon_date_cashflow_times():
    # Coupon dates counted backwards from maturity: 4.5, 3.5, 2.5, 1.5, 0.5.
    flows = _nonzero(cashflows(0.10, 4.5))
    expected = [(0.5, 10.0), (1.5, 10.0), (2.5, 10.0), (3.5, 10.0), (4.5, 110.0)]
    assert len(flows) == len(expected)
    for (t, cf), (t_exp, cf_exp) in zip(flows, expected, strict=True):
        assert t == pytest.approx(t_exp, abs=1e-12)
        assert cf == pytest.approx(cf_exp, abs=1e-12)


def test_off_coupon_date_dirty_clean_accrued():
    # dirty = 10/1.1^0.5 + 10/1.1^1.5 + 10/1.1^2.5 + 10/1.1^3.5 + 110/1.1^4.5
    #       = 1.1^0.5 * (price of the 5y par bond half a year earlier) = 100 * sqrt(1.1)
    #       = 104.88088481701516
    # accrued = coupon * elapsed fraction = 10 * 0.5 = 5 (half a year since the last coupon)
    # clean = dirty - accrued = 99.88088481701516 (below par: linear accrual vs compound yield)
    summed = sum(10.0 / 1.1**t for t in (0.5, 1.5, 2.5, 3.5)) + 110.0 / 1.1**4.5
    assert summed == pytest.approx(100.0 * math.sqrt(1.1), abs=1e-10)

    out = price_from_yield(0.10, 4.5, 0.10)
    assert out["dirty"] == pytest.approx(104.88088481701516, abs=1e-9)
    assert out["accrued"] == pytest.approx(5.0, abs=1e-10)
    assert out["clean"] == pytest.approx(99.88088481701516, abs=1e-9)
    assert out["clean"] == pytest.approx(out["dirty"] - out["accrued"], abs=1e-12)


def test_off_coupon_date_risk_uses_dirty_price():
    # Every flow of the 5y par bond is half a year closer, and all PVs scale by the same
    # sqrt(1.1), so Macaulay = 4.169865446349293 - 0.5 = 3.6698654463492932.
    # modified = Mac / 1.1 = 3.3362413148629937
    # convexity = sum t (t+1) CF_t 1.1^-(t+2) / dirty, t = 0.5..4.5 = 15.715561022171967
    # DV01 = modified * dirty / 1e4 = 3.33624.. * 104.88088.. / 1e4 = 0.03499079410659127
    out = risk(0.10, 4.5, 0.10)
    assert out["macaulay"] == pytest.approx(3.6698654463492932, abs=1e-9)
    assert out["modified"] == pytest.approx(3.3362413148629937, abs=1e-9)
    assert out["convexity"] == pytest.approx(15.715561022171967, abs=1e-8)
    assert out["dv01"] == pytest.approx(0.03499079410659127, abs=1e-11)
    assert out["dv01_bump"] == pytest.approx(
        0.03499079410659127, abs=_bump_tolerance(15.715561022171967, 104.88088481701516)
    )


# --------------------------------------------------------------------------------------
# 6. Semi-annual frequency, yields still effective annual
# --------------------------------------------------------------------------------------


def test_semiannual_cashflows():
    # frequency = 2: 100 * 0.10 / 2 = 5 every half year, redemption added to the last one.
    flows = _nonzero(cashflows(0.10, 2.0, 2))
    expected = [(0.5, 5.0), (1.0, 5.0), (1.5, 5.0), (2.0, 105.0)]
    assert len(flows) == len(expected)
    for (t, cf), (t_exp, cf_exp) in zip(flows, expected, strict=True):
        assert t == pytest.approx(t_exp, abs=1e-12)
        assert cf == pytest.approx(cf_exp, abs=1e-12)


def test_semiannual_bond_price_with_effective_annual_yield():
    # P = 5/1.1^0.5 + 5/1.1 + 5/1.1^1.5 + 105/1.1^2 = 100.42354785602197.
    # It is ABOVE par although coupon = yield, because 5 % per half year compounds to
    # 10.25 % effective. A result of exactly 100 means the yield was treated as nominal
    # semi-annual (y/2 per period), which contradicts yield_convention = effective_annual.
    summed = 5 / 1.1**0.5 + 5 / 1.1 + 5 / 1.1**1.5 + 105 / 1.1**2
    assert summed == pytest.approx(100.42354785602197, abs=1e-11)
    out = price_from_yield(0.10, 2.0, 0.10, 2)
    assert out["dirty"] == pytest.approx(100.42354785602197, abs=1e-9)
    assert out["clean"] == pytest.approx(100.42354785602197, abs=1e-9)
    assert out["accrued"] == pytest.approx(0.0, abs=1e-12)
    # The same bond is at par when the effective yield is 1.05^2 - 1 = 10.25 %.
    assert price_from_yield(0.10, 2.0, 0.1025, 2)["dirty"] == pytest.approx(100.0, abs=1e-9)


def test_semiannual_bond_risk_divides_by_one_plus_effective_yield():
    # With an effective annual yield dP/dy = -sum t CF (1+y)^-(t+1), so
    # modified = Macaulay / (1 + y), NOT Macaulay / (1 + y/2).
    #   Macaulay  = (0.5*5/1.1^0.5 + 1*5/1.1 + 1.5*5/1.1^1.5 + 2*105/1.1^2) / P
    #             = 1.861950860222782
    #   modified  = 1.861950860222782 / 1.1 = 1.6926826002025288
    #   convexity = sum t (t+1) CF 1.1^-(t+2) / P = 4.52282510965569
    #   DV01      = 1.6926826.. * 100.4235478.. / 1e4 = 0.016998519210649436
    out = risk(0.10, 2.0, 0.10, 2)
    assert out["macaulay"] == pytest.approx(1.861950860222782, abs=1e-9)
    assert out["modified"] == pytest.approx(1.6926826002025288, abs=1e-9)
    assert out["convexity"] == pytest.approx(4.52282510965569, abs=1e-8)
    assert out["dv01"] == pytest.approx(0.016998519210649436, abs=1e-11)
    assert out["dv01_bump"] == pytest.approx(
        0.016998519210649436, abs=_bump_tolerance(4.52282510965569, 100.42354785602197)
    )


def test_semiannual_off_coupon_date():
    # 8 % coupon, 2.25y, frequency 2, yield 12 %: flows of 4 at 0.25, 0.75, 1.25, 1.75 and
    # 104 at 2.25. dirty = sum CF / 1.12^t = 94.90655691898557.
    # Period = 0.5y, next coupon in 0.25y => elapsed fraction 0.5, accrued = 4 * 0.5 = 2.
    summed = sum(4 / 1.12**t for t in (0.25, 0.75, 1.25, 1.75)) + 104 / 1.12**2.25
    assert summed == pytest.approx(94.90655691898557, abs=1e-11)
    out = price_from_yield(0.08, 2.25, 0.12, 2)
    assert out["dirty"] == pytest.approx(94.90655691898557, abs=1e-9)
    assert out["accrued"] == pytest.approx(2.0, abs=1e-10)
    assert out["clean"] == pytest.approx(92.90655691898557, abs=1e-9)
    r = risk(0.08, 2.25, 0.12, 2)
    assert r["macaulay"] == pytest.approx(2.056130521157963, abs=1e-9)
    assert r["modified"] == pytest.approx(1.8358308224624669, abs=1e-9)
    assert r["convexity"] == pytest.approx(5.215576553395285, abs=1e-8)
    assert r["dv01"] == pytest.approx(0.017423238244566222, abs=1e-11)


# --------------------------------------------------------------------------------------
# 7. Yield <-> price round trip
# --------------------------------------------------------------------------------------


def test_yield_from_price_known_answers():
    # Par bond: clean 100 <=> y = coupon. Zero: y = (100 / P)^(1/T) - 1 = 1.61051^(1/5) - 1.
    assert yield_from_price(0.10, 5.0, 100.0) == pytest.approx(0.10, abs=1e-9)
    assert yield_from_price(0.0, 5.0, 62.0921323059155) == pytest.approx(0.10, abs=1e-9)
    assert yield_from_price(0.08, 10.0, 87.71086578859058) == pytest.approx(0.10, abs=1e-9)
    # The price argument is CLEAN: 99.88088481701516 clean (104.88.. dirty) is 10 %.
    assert yield_from_price(0.10, 4.5, 99.88088481701516) == pytest.approx(0.10, abs=1e-9)
    assert yield_from_price(0.10, 2.0, 100.0, 2) == pytest.approx(0.1025, abs=1e-9)


@pytest.mark.parametrize(
    ("coupon", "maturity", "frequency"),
    [
        (0.0, 5.0, 1),
        (0.10, 5.0, 1),
        (0.08, 10.0, 1),
        (0.12, 10.0, 1),
        (0.07, 4.5, 1),
        (0.0625, 0.75, 1),
        (0.10, 2.0, 2),
        (0.08, 2.25, 2),
        (0.0725, 29.6, 1),
    ],
)
@pytest.mark.parametrize("yield_rate", [0.02, 0.0664, 0.10, 0.1306, 0.25])
def test_yield_price_round_trip(coupon, maturity, frequency, yield_rate):
    # price_from_yield is strictly decreasing in y, so the inverse is unique.
    clean = price_from_yield(coupon, maturity, yield_rate, frequency)["clean"]
    assert yield_from_price(coupon, maturity, clean, frequency) == pytest.approx(
        yield_rate, abs=1e-8
    )


# --------------------------------------------------------------------------------------
# 8. Forward rates
# --------------------------------------------------------------------------------------


def test_forward_1y4y_from_discount_factor_identity():
    # (1 + y1)^1 (1 + f)^4 = (1 + y5)^5  =>  f = (1.12^5 / 1.10)^(1/4) - 1
    #   1.12^5 = 1.7623416832; / 1.10 = 1.6021288029; ^(1/4) = 1.1250565619514188
    f = forward_rate(0.10, 1.0, 0.12, 5.0)
    assert f == pytest.approx(0.1250565619514188, abs=1e-12)
    # Consistency: DF(1) * DF_fwd(1 -> 5) = DF(5).
    assert discount_factor(0.10, 1.0) * discount_factor(f, 4.0) == pytest.approx(
        discount_factor(0.12, 5.0), rel=1e-12
    )
    # An upward curve implies a forward above the long rate.
    assert f > 0.12


def test_forward_5y5y_from_5y_and_10y():
    # y5 = 12 %, y10 = 13 %: f = (1.13^10 / 1.12^5)^(1/5) - 1 = 0.14008928571428547
    # (exactly 1.13^2 / 1.12 - 1 = 1.2769 / 1.12 - 1).
    f = forward_rate(0.12, 5.0, 0.13, 10.0)
    assert f == pytest.approx(1.2769 / 1.12 - 1.0, abs=1e-12)
    assert f == pytest.approx(0.14008928571428547, abs=1e-12)
    assert discount_factor(0.12, 5.0) * discount_factor(f, 5.0) == pytest.approx(
        discount_factor(0.13, 10.0), rel=1e-12
    )


def test_forward_flat_curve_and_continuous():
    # Flat curve: every forward equals the flat rate.
    assert forward_rate(0.11, 1.0, 0.11, 10.0) == pytest.approx(0.11, abs=1e-12)
    # Continuous compounding: f = (r_b t_b - r_a t_a) / (t_b - t_a) = (0.60 - 0.10) / 4 = 0.125.
    assert forward_rate(0.10, 1.0, 0.12, 5.0, "continuous") == pytest.approx(0.125, abs=1e-12)


def test_forwards_on_contract_example_nodes():
    # Nominal nodes 12.42 / 12.90 / 13.06 %:
    #   1y4y = (1.1290^5 / 1.1242)^(1/4) - 1    = 0.13020319886535203
    #   5y5y = (1.1306^10 / 1.1290^5)^(1/5) - 1 = 0.13220226749335695
    #   1y9y = (1.1306^10 / 1.1242)^(1/9) - 1   = 0.13131335638917774
    assert forward_rate(COP[0], 1.0, COP[1], 5.0) == pytest.approx(0.13020319886535203, abs=1e-12)
    assert forward_rate(COP[1], 5.0, COP[2], 10.0) == pytest.approx(0.13220226749335695, abs=1e-12)
    assert forward_rate(COP[0], 1.0, COP[2], 10.0) == pytest.approx(0.13131335638917774, abs=1e-12)


# --------------------------------------------------------------------------------------
# 9. Breakeven inflation and real rates
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nominal", "real", "expected"),
    [
        # BEI = (1 + n) / (1 + r) - 1
        (0.1242, 0.0499, 0.07076864463282218),  # 1.1242 / 1.0499 - 1
        (0.1290, 0.0648, 0.06029301277235155),  # 1.1290 / 1.0648 - 1
        (0.1306, 0.0664, 0.06020255063765956),  # 1.1306 / 1.0664 - 1
    ],
)
def test_breakeven_contract_example(nominal, real, expected):
    bei = breakeven(nominal, real)
    assert bei == pytest.approx(expected, abs=1e-13)
    # Fisher identity, exact (not the n - r approximation, which is 35 to 65 bp higher here).
    assert (1.0 + real) * (1.0 + bei) == pytest.approx(1.0 + nominal, rel=1e-14)
    assert bei < nominal - real
    # real_rate is the same identity solved for the real leg.
    assert real_rate(nominal, bei) == pytest.approx(real, abs=1e-13)


def test_real_rate_known_value():
    # Policy 12.25 % against 6.24 % inflation: 1.1225 / 1.0624 - 1 = 0.056570030120481896
    # (the subtraction 12.25 - 6.24 = 6.01 would overstate it by 35 bp).
    assert real_rate(0.1225, 0.0624) == pytest.approx(0.056570030120481896, abs=1e-13)
    assert real_rate(0.10, 0.10) == pytest.approx(0.0, abs=1e-15)
    assert real_rate(0.10, 0.0) == pytest.approx(0.10, abs=1e-15)


def test_forward_breakeven_5y5y_is_consistent_with_spot_breakevens():
    # Forward BEI from forward nominal and forward real:
    #   f_n = 0.13220226749335695, f_r = (1.0664^10 / 1.0648^5)^(1/5) - 1 = 0.06800240420736303
    #   (1 + f_n) / (1 + f_r) - 1 = 0.060112096221020206
    # The same number is the forward of the spot breakevens, because BEI discount factors
    # are ratios of nominal and real ones: (1+BEI10)^10 = (1+BEI5)^5 (1+BEI_fwd)^5.
    f_n = forward_rate(COP[1], 5.0, COP[2], 10.0)
    f_r = forward_rate(UVR[1], 5.0, UVR[2], 10.0)
    assert f_r == pytest.approx(0.06800240420736303, abs=1e-12)
    assert breakeven(f_n, f_r) == pytest.approx(0.060112096221020206, abs=1e-12)
    via_spot = forward_rate(breakeven(COP[1], UVR[1]), 5.0, breakeven(COP[2], UVR[2]), 10.0)
    assert via_spot == pytest.approx(0.060112096221020206, abs=1e-12)


# --------------------------------------------------------------------------------------
# 10. Nelson-Siegel exact fit and interpolation
# --------------------------------------------------------------------------------------


def _ns_by_hand(t: float, betas, tau: float) -> float:
    """z(t) = b0 + b1 (1 - e^-x) / x + b2 ((1 - e^-x) / x - e^-x), x = t / tau."""
    x = t / tau
    slope = (1.0 - math.exp(-x)) / x
    return betas[0] + betas[1] * slope + betas[2] * (slope - math.exp(-x))


def test_ns_zero_explicit_formula():
    # t = 4, tau = 2 => x = 2, e^-2 = 0.1353352832366127
    #   slope loading     = (1 - e^-2) / 2          = 0.43233235838169365
    #   curvature loading = 0.43233235838169365 - e^-2 = 0.29699707514508095
    #   z = 0.13 - 0.02 * 0.432332358.. + 0.01 * 0.296997075.. = 0.12432332358381694
    assert ns_zero(4.0, (0.13, -0.02, 0.01), 2.0) == pytest.approx(0.12432332358381694, abs=1e-13)
    # Long end tends to b0; a pure level curve is flat.
    assert ns_zero(1e6, (0.13, -0.02, 0.01), 2.0) == pytest.approx(0.13, abs=1e-6)
    assert ns_zero(3.3, (0.11, 0.0, 0.0), 2.0) == pytest.approx(0.11, abs=1e-15)


@pytest.mark.parametrize("tau", [0.5, 1.0, 2.0, 3.0, 5.0])
@pytest.mark.parametrize("zeros", [COP, UVR, (0.13, 0.11, 0.12), (0.05, 0.09, 0.08)])
def test_ns_exact_fit_reproduces_the_three_nodes(tau, zeros):
    # Three parameters, three nodes, fixed tau: a 3x3 linear system with a unique solution,
    # so the fitted curve must pass through every node.
    betas = ns_fit_exact(TENORS, zeros, tau)
    assert len(betas) == 3
    for tenor, zero in zip(TENORS, zeros, strict=True):
        assert ns_zero(tenor, betas, tau) == pytest.approx(zero, abs=1e-10)
        assert _ns_by_hand(tenor, betas, tau) == pytest.approx(zero, abs=1e-10)


@pytest.mark.parametrize(
    ("tau", "betas", "z3", "z7_5"),
    [
        # Solution of the 3x3 system on the nominal nodes, solved independently.
        (
            1.0,
            (0.13226699961990593, -0.009951887381268528, -0.00672191755321147),
            0.1273204424992726,
            0.13004877301896473,
        ),
        (
            2.0,
            (0.13228766083476293, -0.010831758370776611, 0.0024182339773785445),
            0.12739060433472313,
            0.1300399474853397,
        ),
        (
            3.0,
            (0.1315197284619406, -0.009795389572490232, 0.007546831747668439),
            0.12732204458720875,
            0.1300746528047722,
        ),
    ],
)
def test_ns_exact_fit_known_betas(tau, betas, z3, z7_5):
    fitted = ns_fit_exact(TENORS, COP, tau)
    for got, want in zip(fitted, betas, strict=True):
        assert got == pytest.approx(want, abs=1e-9)
    assert interp_zero(3.0, TENORS, COP, method="ns", tau=tau) == pytest.approx(z3, abs=1e-10)
    assert interp_zero(7.5, TENORS, COP, method="ns", tau=tau) == pytest.approx(z7_5, abs=1e-10)


def test_interp_zero_default_is_ns_with_tau_2():
    assert interp_zero(3.0, TENORS, COP) == pytest.approx(0.12739060433472313, abs=1e-10)


@pytest.mark.parametrize("tau", [1.0, 2.0, 3.0])
def test_flat_curve_gives_level_only_betas(tau):
    # A constant satisfies the system with b1 = b2 = 0, and the solution is unique.
    betas = ns_fit_exact(TENORS, (0.11, 0.11, 0.11), tau)
    assert betas[0] == pytest.approx(0.11, abs=1e-10)
    assert betas[1] == pytest.approx(0.0, abs=1e-10)
    assert betas[2] == pytest.approx(0.0, abs=1e-10)


@pytest.mark.parametrize("method", ["ns", "linear"])
@pytest.mark.parametrize("years", [1.0, 1.5, 2.5, 5.0, 7.3, 10.0])
def test_flat_curve_interpolates_to_the_flat_rate(method, years):
    flat = (0.11, 0.11, 0.11)
    assert interp_zero(years, TENORS, flat, method=method) == pytest.approx(0.11, abs=1e-10)


@pytest.mark.parametrize("method", ["ns", "linear"])
def test_interp_zero_returns_the_nodes_at_the_nodes(method):
    for tenor, zero in zip(TENORS, COP, strict=True):
        assert interp_zero(tenor, TENORS, COP, method=method) == pytest.approx(zero, abs=1e-10)


def test_linear_interpolation_midpoints():
    # Linear in the zero rate itself:
    #   t = 3 is the midpoint of [1, 5]:    (0.1242 + 0.1290) / 2 = 0.1266
    #   t = 7.5 is the midpoint of [5, 10]: (0.1290 + 0.1306) / 2 = 0.1298
    #   t = 2 is a quarter of [1, 5]:       0.1242 + 0.25 * 0.0048 = 0.1254
    assert interp_zero(3.0, TENORS, COP, method="linear") == pytest.approx(0.1266, abs=1e-12)
    assert interp_zero(7.5, TENORS, COP, method="linear") == pytest.approx(0.1298, abs=1e-12)
    assert interp_zero(2.0, TENORS, COP, method="linear") == pytest.approx(0.1254, abs=1e-12)


@pytest.mark.parametrize("method", ["ns", "linear"])
@pytest.mark.parametrize("years", [0.0, 0.5, 0.999, 10.001, 30.0])
def test_extrapolation_raises(method, years):
    with pytest.raises(ValueError):
        interp_zero(years, TENORS, COP, method=method)


# --------------------------------------------------------------------------------------
# 11. Par yields
# --------------------------------------------------------------------------------------


def _upward(t: float) -> float:
    """Known upward zero curve, effective annual: 8.5 % at 1y rising 50 bp per year."""
    return 0.08 + 0.005 * t


# DF(i) = (1 + z(i))^-i for i = 1..5 on the curve above:
#   1.085^-1, 1.090^-2, 1.095^-3, 1.100^-4, 1.105^-5
UPWARD_DFS = (
    0.9216589861751152,
    0.84167999326656,
    0.7616538513645839,
    0.6830134553650705,
    0.6069998865359639,
)
# c = (1 - DF(5)) / sum DF(i) = 0.3930001134640361 / 3.8150061827073035
UPWARD_PAR_5Y = 0.10301427983932886


@pytest.mark.parametrize("flat", [0.0499, 0.10, 0.1306])
@pytest.mark.parametrize("years", [1, 2, 5, 10])
def test_par_yield_on_flat_curve_is_the_flat_rate(flat, years):
    # (1 - v^n) / sum_{i=1..n} v^i = (1 - v^n) / (v (1 - v^n) / (1 - v)) = (1 - v) / v = r.
    assert par_yield(years, lambda _t: flat) == pytest.approx(flat, abs=1e-12)


def test_par_yield_on_upward_curve():
    dfs = [(1.0 + _upward(i)) ** -i for i in range(1, 6)]
    for got, want in zip(dfs, UPWARD_DFS, strict=True):
        assert got == pytest.approx(want, abs=1e-14)
    assert (1.0 - dfs[-1]) / sum(dfs) == pytest.approx(UPWARD_PAR_5Y, abs=1e-14)

    assert par_yield(5, _upward) == pytest.approx(UPWARD_PAR_5Y, abs=1e-12)
    # 1y par yield is the 1y zero; on an upward curve par(5) lies below the 5y zero (10.5 %).
    assert par_yield(1, _upward) == pytest.approx(0.085, abs=1e-12)
    assert par_yield(5, _upward) < _upward(5.0)


def test_par_yield_continuous_flat_curve():
    # With continuously compounded zeros DF(i) = e^(-r i), and an annual-coupon par yield is
    # (1 - e^(-r n)) / sum e^(-r i) = e^r - 1. For r = ln(1.1) that is exactly 10 %.
    rate = math.log(1.1)
    assert par_yield(5, lambda _t: rate, "continuous") == pytest.approx(0.10, abs=1e-12)


def test_bond_with_par_coupon_prices_at_100_on_the_curve():
    # P = 100 c sum DF(i) + 100 DF(n) = 100 (1 - DF(n)) + 100 DF(n) = 100 by construction.
    coupon = par_yield(5, _upward)
    out = price_from_curve(coupon, 5.0, _upward)
    assert out["dirty"] == pytest.approx(100.0, abs=1e-9)
    assert out["clean"] == pytest.approx(100.0, abs=1e-9)
    assert out["accrued"] == pytest.approx(0.0, abs=1e-12)


def test_price_from_curve_known_value():
    # 10 % coupon, 5y, on the upward curve:
    #   10 * (0.92165899 + 0.84167999 + 0.76165385 + 0.68301346) + 110 * 0.60699989
    #   = 98.85005038066933  (below par: coupon 10 % < par yield 10.30 %)
    explicit = 10.0 * sum(UPWARD_DFS[:4]) + 110.0 * UPWARD_DFS[4]
    assert explicit == pytest.approx(98.85005038066933, abs=1e-11)
    out = price_from_curve(0.10, 5.0, _upward)
    assert out["dirty"] == pytest.approx(98.85005038066933, abs=1e-9)


# --------------------------------------------------------------------------------------
# 12. Curve pricing vs yield pricing on a flat curve
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("coupon", "maturity", "frequency"),
    [(0.0, 5.0, 1), (0.10, 5.0, 1), (0.08, 10.0, 1), (0.10, 4.5, 1), (0.08, 2.25, 2)],
)
@pytest.mark.parametrize("flat", [0.0664, 0.10, 0.1306])
def test_price_from_flat_curve_equals_price_from_yield(coupon, maturity, frequency, flat):
    # Discounting every flow at the same effective annual zero is the definition of the yield.
    by_curve = price_from_curve(coupon, maturity, lambda _t: flat, frequency)
    by_yield = price_from_yield(coupon, maturity, flat, frequency)
    for key in ("dirty", "clean", "accrued"):
        assert by_curve[key] == pytest.approx(by_yield[key], abs=1e-9)


# --------------------------------------------------------------------------------------
# 13. Percentile rank and z-score
# --------------------------------------------------------------------------------------

HISTORY = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0])


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Share of history <= value, times 100. None of these values is in the history, so
        # "<=", "<" and mid-rank tie rules all agree; ties are deliberately not tested.
        (0.5, 0.0),  # below every observation
        (2.5, 20.0),  # 2 of 10
        (5.5, 50.0),  # 5 of 10
        (9.5, 90.0),  # 9 of 10
        (11.0, 100.0),  # above every observation
    ],
)
def test_percentile_rank_without_ties(value, expected):
    assert percentile_rank(HISTORY, value) == pytest.approx(expected, abs=1e-9)


def test_percentile_rank_ignores_nan_and_order():
    # NaN rows are dropped from numerator and denominator: still 5 of 10, not 5 of 13.
    shuffled = np.array([7.0, np.nan, 2.0, 10.0, 1.0, np.nan, 5.0, 9.0, 3.0, 8.0, 4.0, 6.0, np.nan])
    assert percentile_rank(shuffled, 5.5) == pytest.approx(50.0, abs=1e-9)
    assert percentile_rank(shuffled, 2.5) == pytest.approx(20.0, abs=1e-9)


def test_percentile_rank_is_monotone_and_bounded():
    ranks = [percentile_rank(HISTORY, v) for v in (-3.0, 1.5, 4.5, 4.6, 8.5, 99.0)]
    assert ranks == sorted(ranks)
    assert all(0.0 <= r <= 100.0 for r in ranks)


def test_zscore_known_value():
    # mean = 5.5; sum of squared deviations = 82.5.
    #   population sd (ddof = 0) = sqrt(8.25)   = 2.8722813232690143 => z(12) = 2.263009527424072
    #   sample sd (ddof = 1)     = sqrt(82.5/9) = 3.0276503540974917 => z(12) = 2.146879341996403
    # The contract does not say which one; either is accepted here and the choice is an open
    # question in the review. Anything else (wrong mean, variance instead of sd) fails.
    z = zscore(HISTORY, 12.0)
    population = 6.5 / math.sqrt(8.25)
    sample = 6.5 / math.sqrt(82.5 / 9.0)
    assert population == pytest.approx(2.263009527424072, abs=1e-12)
    assert sample == pytest.approx(2.146879341996403, abs=1e-12)
    assert z == pytest.approx(population, abs=1e-9) or z == pytest.approx(sample, abs=1e-9)


def test_zscore_centre_sign_and_nan():
    assert zscore(HISTORY, 5.5) == pytest.approx(0.0, abs=1e-12)
    assert zscore(HISTORY, 1.0) == pytest.approx(-zscore(HISTORY, 10.0), abs=1e-12)
    assert zscore(HISTORY, 1.0) < 0.0
    with_nan = np.concatenate([HISTORY, [np.nan, np.nan]])
    assert zscore(with_nan, 12.0) == pytest.approx(zscore(HISTORY, 12.0), abs=1e-12)


# --------------------------------------------------------------------------------------
# 14. PCA
# --------------------------------------------------------------------------------------

FACTOR = np.array([1.0, 2.0, 3.0]) / math.sqrt(14.0)  # unit length


def _one_factor_changes(rows: int = 500) -> np.ndarray:
    # changes_t = s_t * FACTOR + noise, sd(s) = 1, sd(noise) = 1e-3 per column.
    # Covariance = FACTOR FACTOR' + 1e-6 I (in expectation): eigenvalues 1 + 1e-6, 1e-6, 1e-6,
    # first eigenvector FACTOR, explained share of the first = (1 + 1e-6) / (1 + 3e-6) > 0.999.
    rng = np.random.default_rng(20261007)
    scores = rng.standard_normal(rows)
    noise = 1e-3 * rng.standard_normal((rows, 3))
    return scores[:, None] * FACTOR[None, :] + noise


def test_pca_one_common_factor():
    changes = _one_factor_changes()
    out = pca(changes)
    explained = np.asarray(out["explained"], dtype=float)
    loadings = np.asarray(out["loadings"], dtype=float)

    assert out["n"] == 500
    assert explained.shape == (3,)
    assert loadings.shape == (3, 3)
    assert float(explained.sum()) == pytest.approx(1.0, abs=1e-9)
    assert np.all(explained >= -1e-12)
    assert list(explained) == sorted(explained, reverse=True)
    assert explained[0] > 0.99

    # Row 0 = first component (the contract's example shows one 3-vector per component).
    # Proportional to FACTOR up to sign and scale: compare unit vectors. Sampling error of the
    # eigenvector with noise/signal = 1e-3 and 500 rows is of order 1e-3 / sqrt(500) ~ 5e-5.
    first = loadings[0] / np.linalg.norm(loadings[0])
    first = first * np.sign(float(first @ FACTOR))
    assert first == pytest.approx(FACTOR, abs=1e-3)
    assert abs(float(first @ FACTOR)) == pytest.approx(1.0, abs=1e-6)


def test_pca_is_deterministic_and_components_are_orthogonal():
    changes = _one_factor_changes()
    a, b = pca(changes), pca(changes.copy())
    assert a["explained"] == pytest.approx(b["explained"], abs=0.0)
    loadings = np.asarray(a["loadings"], dtype=float)
    unit = loadings / np.linalg.norm(loadings, axis=1, keepdims=True)
    assert unit @ unit.T == pytest.approx(np.eye(3), abs=1e-8)


# --------------------------------------------------------------------------------------
# 15. Scenario shocks
# --------------------------------------------------------------------------------------


def test_apply_shock_adds_basis_points_to_decimal_nodes():
    # Contract, common rules: rates are decimals inside Python and 1 bp = 1e-4.
    #   0.1242 + 100 bp = 0.1342;  0.1290 + 50 bp = 0.1340;  0.1306 - 25 bp = 0.1281.
    # If the implementation expects percent nodes (12.42 -> 13.42) this test fails by a factor
    # of 100 in the shock; the unit of `nodes` is not stated next to the signature (see review).
    nodes = {1.0: 0.1242, 5.0: 0.1290, 10.0: 0.1306}
    shocked = apply_shock(nodes, {1.0: 100.0, 5.0: 50.0, 10.0: -25.0})
    assert set(shocked) == {1.0, 5.0, 10.0}
    assert shocked[1.0] == pytest.approx(0.1342, abs=1e-14)
    assert shocked[5.0] == pytest.approx(0.1340, abs=1e-14)
    assert shocked[10.0] == pytest.approx(0.1281, abs=1e-14)
    # The input is not mutated.
    assert nodes == {1.0: 0.1242, 5.0: 0.1290, 10.0: 0.1306}


def test_apply_shock_zero_and_parallel():
    nodes = {1.0: 0.1242, 5.0: 0.1290, 10.0: 0.1306}
    same = apply_shock(nodes, {1.0: 0.0, 5.0: 0.0, 10.0: 0.0})
    assert same == pytest.approx(nodes, abs=1e-15)
    up = apply_shock(nodes, {1.0: 100.0, 5.0: 100.0, 10.0: 100.0})
    # A parallel shock leaves slopes unchanged: 10y - 1y stays at 64 bp.
    assert up[10.0] - up[1.0] == pytest.approx(0.0064, abs=1e-14)
    assert up[5.0] - nodes[5.0] == pytest.approx(0.01, abs=1e-14)


def test_parallel_shock_price_change_matches_duration_convexity():
    # 10y zero at 13.06 %, +100 bp. Exact: (1.1306 / 1.1406)^10 - 1 = -0.08424...; the
    # second-order estimate -D_mod dy + C dy^2 / 2 with D_mod = 10 / 1.1306 and
    # C = 110 / 1.1306^2 must agree with it to third order (|error| < 3e-4).
    nodes = {10.0: 0.1306}
    shocked = apply_shock(nodes, {10.0: 100.0})
    before = price_from_yield(0.0, 10.0, nodes[10.0])["dirty"]
    after = price_from_yield(0.0, 10.0, shocked[10.0])["dirty"]
    exact = (1.1306 / 1.1406) ** 10 - 1.0
    assert after / before - 1.0 == pytest.approx(exact, abs=1e-10)
    r = risk(0.0, 10.0, 0.1306)
    estimate = -r["modified"] * 0.01 + 0.5 * r["convexity"] * 0.01**2
    assert estimate == pytest.approx(exact, abs=3e-4)
