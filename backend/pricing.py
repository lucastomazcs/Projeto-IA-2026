"""Financial guardrails around a learned price or a comparable-price baseline."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from math import isfinite


@dataclass(frozen=True)
class PriceResult:
    minimum_price: float
    suggested_price: float | None
    market_median: float | None
    market_low: float | None
    market_high: float | None
    viable: bool
    explanation: str
    recommendation_basis: str = "market"
    reference_price: float | None = None


def calculate_minimum_price(
    variable_cost: float,
    fixed_fee: float,
    percentage_fee: float,
    target_margin: float,
) -> float:
    """Return minimum sale price for target margin over sale price.

    percentage_fee and target_margin are decimal fractions (e.g. 0.16).
    """
    if not all(isfinite(value) for value in (variable_cost, fixed_fee, percentage_fee, target_margin)):
        raise ValueError("Os valores devem ser números finitos.")
    if variable_cost < 0 or fixed_fee < 0:
        raise ValueError("Custos e tarifas não podem ser negativos.")
    if not 0 <= percentage_fee < 1:
        raise ValueError("A taxa percentual deve estar entre 0 (inclusive) e 1.")
    if not 0 <= target_margin < 1:
        raise ValueError("A margem-alvo deve estar entre 0 (inclusive) e 1.")

    denominator = Decimal("1") - Decimal(str(percentage_fee)) - Decimal(str(target_margin))
    if denominator <= 0:
        raise ValueError("Taxa percentual e margem-alvo devem somar menos que 100%.")

    return float((Decimal(str(variable_cost)) + Decimal(str(fixed_fee))) / denominator)


def recommend_price(
    variable_cost: float,
    fixed_fee: float,
    percentage_fee: float,
    target_margin: float,
    comparable_prices: list[float],
    learned_price: float | None = None,
) -> PriceResult:
    """Calculate a viable floor and a market-informed recommendation.

    Use a validated learned price when supplied, otherwise the comparable median.
    Raise the recommendation to the cost floor when necessary, without changing
    the original reference or presenting the floor as an AI prediction.
    """
    floor = calculate_minimum_price(
        variable_cost, fixed_fee, percentage_fee, target_margin
    )
    if learned_price is not None and (not isfinite(learned_price) or learned_price <= 0):
        raise ValueError("A estimativa da IA deve ser positiva e finita.")
    converted = [float(price) for price in comparable_prices]
    if any(not isfinite(price) for price in converted):
        raise ValueError("Os preços comparáveis devem ser números finitos.")
    cent = Decimal("0.01")
    prices = sorted(Decimal(str(price)).quantize(cent, rounding=ROUND_HALF_UP) for price in converted if price > 0)
    prices = [price for price in prices if price > 0]
    rounded_floor = float(Decimal(str(floor)).quantize(Decimal("0.01"), rounding=ROUND_CEILING))
    if not prices:
        return PriceResult(
            minimum_price=rounded_floor,
            suggested_price=rounded_floor if rounded_floor > 0 else None,
            market_median=None,
            market_low=None,
            market_high=None,
            viable=False,
            explanation=("Preço sugerido pelos seus custos, taxas e margem desejada. Sem preços comparáveis válidos no catálogo."
                         if rounded_floor > 0 else "Informe custos para obter uma recomendação sem preços de mercado."),
            recommendation_basis="cost",
        )

    middle = len(prices) // 2
    median = prices[middle] if len(prices) % 2 else (prices[middle - 1] + prices[middle]) / 2
    median = float(median.quantize(cent, rounding=ROUND_HALF_UP))
    low = float(prices[max(0, int((len(prices) - 1) * 0.25))])
    high = float(prices[min(len(prices) - 1, int((len(prices) - 1) * 0.75))])
    reference = median if learned_price is None else float(Decimal(str(learned_price)).quantize(cent, rounding=ROUND_HALF_UP))
    if reference <= 0:
        raise ValueError("A estimativa da IA deve ser de pelo menos um centavo.")
    viable = reference >= rounded_floor
    suggestion = max(reference, rounded_floor)
    if learned_price is not None:
        explanation = ("Preço estimado pelo modelo de regressão com anúncios sintéticos, respeitando seus custos e margem."
                       if viable else "A IA estimou um valor abaixo do mínimo pelos seus custos. A sugestão foi elevada para preservar a margem desejada.")
        basis = "ai" if viable else "cost_above_ai"
    else:
        explanation = ("Mediana dos comparáveis atende ao preço mínimo viável." if viable else
                       "Preço sugerido pelos custos para preservar sua margem. Está acima da mediana dos anúncios sintéticos comparáveis.")
        basis = "market" if viable else "cost_above_market"

    return PriceResult(
        minimum_price=rounded_floor,
        suggested_price=suggestion,
        market_median=round(median, 2),
        market_low=round(low, 2),
        market_high=round(high, 2),
        viable=viable,
        explanation=explanation,
        recommendation_basis=basis,
        reference_price=reference,
    )


if __name__ == "__main__":
    example = recommend_price(
        variable_cost=60,
        fixed_fee=5,
        percentage_fee=0.16,
        target_margin=0.15,
        comparable_prices=[98, 101, 104.90, 110, 115],
    )
    print(example)
