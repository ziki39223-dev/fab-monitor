"""CMDB 资产台账路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import FabAsset
from app.schemas.fab_schemas import AssetCreate, AssetResponse, AssetUpdate

router = APIRouter(prefix="/fab", tags=["fab-assets"])


@router.get("/assets", response_model=list[AssetResponse])
async def list_assets(
    asset_type: str | None = None,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(FabAsset).order_by(FabAsset.asset_code)
    if asset_type:
        query = query.where(FabAsset.asset_type == asset_type)
    if status:
        query = query.where(FabAsset.status == status)
    return (await db.execute(query)).scalars().all()


@router.get("/assets/{asset_id}", response_model=AssetResponse)
async def get_asset(asset_id: int, db: AsyncSession = Depends(get_db)):
    asset = await db.get(FabAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="资产不存在")
    return asset


@router.post("/assets", response_model=AssetResponse, status_code=201)
async def create_asset(data: AssetCreate, db: AsyncSession = Depends(get_db)):
    dup = await db.execute(select(FabAsset).where(FabAsset.asset_code == data.asset_code))
    if dup.scalars().first() is not None:
        raise HTTPException(status_code=409, detail=f"资产编号 {data.asset_code} 已存在")
    asset = FabAsset(**data.model_dump())
    db.add(asset)
    await db.flush()
    await db.refresh(asset)
    return asset


@router.patch("/assets/{asset_id}", response_model=AssetResponse)
async def update_asset(asset_id: int, data: AssetUpdate, db: AsyncSession = Depends(get_db)):
    asset = await db.get(FabAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="资产不存在")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(asset, field, value)
    await db.flush()
    await db.refresh(asset)
    return asset


@router.delete("/assets/{asset_id}", status_code=204)
async def delete_asset(asset_id: int, db: AsyncSession = Depends(get_db)):
    asset = await db.get(FabAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="资产不存在")
    await db.delete(asset)
    await db.flush()
