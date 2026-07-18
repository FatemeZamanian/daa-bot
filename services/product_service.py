import json

from sqlalchemy import select

from db import async_session
from models.product import Product


async def create_product(
    title: str,
    description: str | None,
    price: float,
    images: list[str],
    colors: list[str] | None = None,
    sizes: list[str] | None = None,
    code: str | None = None,
) -> Product:
    async with async_session() as session:
        product = Product(
            title=title,
            description=description,
            price=price,
            images=json.dumps(images),
            colors=json.dumps(colors) if colors else None,
            sizes=json.dumps(sizes) if sizes else None,
            code=code,
        )
        session.add(product)
        await session.commit()
        await session.refresh(product)
        return product


async def get_product(product_id: int) -> Product | None:
    async with async_session() as session:
        result = await session.execute(select(Product).where(Product.id == product_id))
        return result.scalar_one_or_none()


async def get_all_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(select(Product).order_by(Product.id.desc()))
        return list(result.scalars().all())


def get_images(product: Product) -> list[str]:
    return json.loads(product.images) if product.images else []


def get_colors(product: Product) -> list[str]:
    return json.loads(product.colors) if product.colors else []


def get_sizes(product: Product) -> list[str]:
    return json.loads(product.sizes) if product.sizes else []