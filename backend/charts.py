"""Render price, cost and margin charts on the Python server."""

import base64
import io
from threading import Lock

from matplotlib.figure import Figure

from backend.pricing import calculate_minimum_price

_lock = Lock()


def render_charts(result, listings, values: dict, price_ai: dict | None = None) -> dict[str, str]:
    images = {}

    def save(name: str, figure: Figure):
        buffer = io.BytesIO()
        figure.savefig(buffer, format="svg", bbox_inches="tight", facecolor="white")
        images[name] = "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
        figure.clear()

    with _lock:
        if price_ai and price_ai.get("available"):
            figure = Figure(figsize=(9, 4), layout="constrained")
            axes = figure.subplots()
            numbers = [result.market_median, price_ai["estimate"], result.suggested_price]
            bars = axes.bar(["Mediana dos anúncios", "Estimativa da IA", "Sugestão com custos"], numbers,
                            color=["#a2b2c9", "#315c9c", "#5c918b"], width=.55)
            axes.bar_label(bars, labels=[f'R$ {value:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.') for value in numbers], padding=6, fontsize=9)
            axes.axhline(result.minimum_price, linestyle="--", color="#b1793e", label="Mínimo pelos custos")
            axes.set_ylabel("Preço em reais · dados sintéticos")
            axes.set_ylim(0, max(*numbers, result.minimum_price) * 1.2)
            axes.legend(fontsize=8)
            axes.grid(axis="y", alpha=.15)
            save("prediction", figure)
        if listings:
            figure = Figure(figsize=(9, 4), layout="constrained")
            axes = figure.subplots()
            axes.bar(range(len(listings)), [r["preco"] for r in listings], color="#7896bf", width=.65)
            axes.set_xticks(range(len(listings)), [r["loja"][:22] for r in listings], rotation=30, ha="right", fontsize=8)
            axes.axhline(result.minimum_price, color="#b1793e", linestyle="--", label="Mínimo com margem")
            if result.suggested_price is not None:
                axes.axhline(result.suggested_price, color="#315c9c", linestyle=":", label="Preço sugerido")
            axes.set_ylabel("Preço em reais")
            axes.legend(fontsize=8)
            axes.grid(axis="y", alpha=.15)
            save("market", figure)
        if result.suggested_price is not None:
            price = result.suggested_price
            profit = price * (1 - values["fees"] / 100) - values["cost"] - values["shipping"] - values["fixed_fee"]
            figure = Figure(figsize=(7, 4), layout="constrained")
            axes = figure.subplots()
            axes.pie([values["cost"], values["shipping"], values["fixed_fee"], price * values["fees"] / 100, max(profit, 0)],
                     labels=["Produto", "Frete e outros", "Tarifa fixa", "Taxas", "Lucro"],
                     colors=["#233d64", "#7896bf", "#bac9de", "#d6a872", "#5c918b"],
                     wedgeprops={"width": .4}, textprops={"fontsize": 10})
            save("costs", figure)
        figure = Figure(figsize=(9, 4), layout="constrained")
        axes = figure.subplots()
        margins = sorted(set(range(0, 61, 5)) | {values["margin"]})
        margins = [m for m in margins if m + values["fees"] < 100]
        floors = [calculate_minimum_price(values["cost"] + values["shipping"], values["fixed_fee"], values["fees"] / 100, m / 100) for m in margins]
        axes.plot(margins, floors, color="#315c9c", marker="o", markersize=4)
        axes.axvline(values["margin"], color="#aab6c6", linestyle="--")
        axes.set_xlabel("Margem desejada (%)")
        axes.set_ylabel("Preço mínimo em reais")
        axes.grid(alpha=.15)
        save("margin", figure)
    return images
