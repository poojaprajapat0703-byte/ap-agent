"""Pydantic schemas shared by parser, LLM extractor, matcher and UI."""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    hsn: str
    qty: int
    unit_price: float
    amount: float


class ExtractedInvoice(BaseModel):
    invoice_no: Optional[str] = None
    invoice_date: Optional[str] = None        # ISO yyyy-mm-dd
    vendor_name: Optional[str] = None
    vendor_gstin: Optional[str] = None
    po_number: Optional[str] = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Optional[float] = None
    tax_type: Optional[Literal["CGST_SGST", "IGST"]] = None
    gst_rate: Optional[float] = None          # total rate, e.g. 18 (= 9 + 9)
    tax_amount: Optional[float] = None
    total: Optional[float] = None


class Check(BaseModel):
    name: str
    status: Literal["pass", "review", "reject"]
    detail: str


class MatchResult(BaseModel):
    status: Literal["auto_approve", "needs_review", "reject"]
    confidence: float
    checks: list[Check]
    explanation: str
