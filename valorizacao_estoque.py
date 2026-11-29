"""
valorizacao_estoque.py — Preço usado para valorizar as contagens de estoque.

Ordem de busca do preço (média ponderada das compras, todo o histórico do banco):
  1. código do item (sku_item_id) nas compras da própria unidade
  2. insumo_id nas compras da própria unidade (regra antiga)
  3. código do item (sku_item_id) nas compras de qualquer unidade do grupo
  4. sem preço → 0

O insumo_id não é estável entre importações de contagem e de compra, por isso
casar só por ele deixava itens comprados valendo zero no estoque.
"""

# True = itens operacionais (códigos XX.400 e XX.301) deixam de entrar no
# estoque do CMV semanal, como já acontece com as compras deles.
EXCLUIR_OPERACIONAL_DO_ESTOQUE = True

_SQL_MEDIA = (
    "SELECT {chave}, SUM(valor_total) / NULLIF(SUM(quantidade), 0) FROM compras "
    "WHERE valor_total > 0 AND quantidade > 0 AND {chave} IS NOT NULL {filtro} "
    "GROUP BY {chave}"
)


def _mapa(db, chave: str, uid: int | None = None) -> dict:
    filtro = "AND unidade_id = ?" if uid is not None else ""
    params = (uid,) if uid is not None else ()
    rows = db.execute(_SQL_MEDIA.format(chave=chave, filtro=filtro), params).fetchall()
    return {r[0]: float(r[1]) for r in rows if r[0] not in (None, "") and r[1]}


class PrecosEstoque:
    """Preços de uma unidade. Carregar uma vez e reutilizar entre datas."""

    def __init__(self, db, uid: int):
        self.sku_unidade = _mapa(db, "sku_item_id", uid)
        self.insumo_unidade = _mapa(db, "insumo_id", uid)
        self.sku_grupo = _mapa(db, "sku_item_id")
        self.operacionais = {
            r[0] for r in db.execute(
                "SELECT sku_item_id FROM sku_codigos "
                "WHERE full_code LIKE '__.400-%' OR full_code LIKE '__.301-%'"
            ).fetchall()
        }

    def preco(self, insumo_id, sku_item_id=None) -> float:
        if sku_item_id and sku_item_id in self.sku_unidade:
            return self.sku_unidade[sku_item_id]
        if insumo_id is not None and insumo_id == insumo_id:  # descarta NaN/NA
            p = self.insumo_unidade.get(int(insumo_id))
            if p:
                return p
        if sku_item_id and sku_item_id in self.sku_grupo:
            return self.sku_grupo[sku_item_id]
        return 0.0


def valor_estoque(db, uid: int, data: str, precos: PrecosEstoque | None = None,
                  excluir_operacional: bool = False) -> float:
    """Valor em R$ da contagem de uma unidade numa data."""
    precos = precos or PrecosEstoque(db, uid)
    rows = db.execute(
        "SELECT insumo_id, sku_item_id, quantidade FROM contagens "
        "WHERE unidade_id=? AND data=? AND quantidade > 0",
        (uid, data),
    ).fetchall()
    return sum(
        float(qtd) * precos.preco(iid, sku)
        for iid, sku, qtd in rows
        if not (excluir_operacional and sku in precos.operacionais)
    )
