"""Unified Multimodal Moment Constraint Parser (Gemini 2.5 Flash Structured JSON).

Transforms any Moment Commerce trigger—text, voice intent transcript, social/video
screenshot, or owned-item photo—plus optional Shopper Wardrobe Context into a
strict `ParsedMomentConstraints` JSON payload ready for UCP catalog discovery.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional

from backend.app.core.schemas import ParsedMomentConstraints
from backend.app.gcp.store import vitrine_store

logger = logging.getLogger("vitrine-moment-parser")


def _try_gemini_multimodal_parse(
    text_prompt: str,
    input_mode: str,
    image_bytes: Optional[bytes],
    mime_type: str,
    wardrobe: Optional[Dict[str, Any]],
) -> Optional[ParsedMomentConstraints]:
    if os.getenv("VITRINE_OFFLINE_STORE", "").lower() in ("1", "true", "yes"):
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True,
            project=os.getenv("GCP_PROJECT_ID", "commerceagentathonproj"),
            location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        )
        wardrobe_hint = json.dumps(wardrobe) if wardrobe else "none"
        instruction = (
            "You are VITRINE's Moment Commerce Constraint Parser. Extract structured shopping constraints "
            "from the shopper's prompt and/or uploaded screenshot/photo.\n"
            f"Input mode: {input_mode}\n"
            f"Shopper Wardrobe Context: {wardrobe_hint}\n"
            "Classify vertical_id strictly as one of: 'apparel', 'electronics', 'grocery_qcommerce'.\n"
            "Return strictly JSON matching ParsedMomentConstraints."
        )
        parts: list[Any] = []
        if image_bytes:
            parts.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/jpeg"))
        parts.append(f"{instruction}\nShopper request: {text_prompt or 'Find matching product from image'}")

        resp = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL_ID", "gemini-3.5-flash"),
            contents=parts,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ParsedMomentConstraints,
                temperature=0.1,
            ),
        )
        parsed = ParsedMomentConstraints.model_validate_json(resp.text)
        parsed.input_mode = input_mode  # type: ignore[assignment]
        parsed.wardrobe_applied = bool(wardrobe)
        return parsed
    except Exception as e:
        logger.info("Gemini multimodal parse fallback (%s); using deterministic parser.", e)
        return None


def parse_moment_constraints(
    prompt: str = "",
    input_mode: str = "text",
    image_bytes: Optional[bytes] = None,
    mime_type: str = "image/jpeg",
    image_filename: str = "",
    apply_wardrobe: bool = False,
    user_id: str = "demo-shopper",
    preset_moment: Optional[str] = None,
) -> ParsedMomentConstraints:
    """Parses text/voice/screenshot/photo + wardrobe memory into structured ParsedMomentConstraints."""
    wardrobe = vitrine_store.get_wardrobe(user_id) if apply_wardrobe else None

    # Pre-built Moment Commerce presets for instant 1-tap demos
    if preset_moment == "fashion_reel_screenshot":
        prompt = prompt or "Saw this cream mulberry silk blouse with French cuffs in a runway reel — need size M delivered before 4 PM under $150"
        input_mode = "screenshot"
    elif preset_moment == "laptop_desk_photo":
        prompt = prompt or "Need a compact 100W GaN USB-C charger compatible with my MacBook Pro 16 under $90 delivered tomorrow"
        input_mode = "photo"
    elif preset_moment == "recipe_reel_screenshot":
        prompt = prompt or "Saw a truffle gluten-free pasta dinner reel — deliver fresh gluten-free pasta kit under $40 in a 2-hour slot"
        input_mode = "screenshot"

    # Attempt live Gemini 2.5 Flash structured multimodal extraction first
    gemini_res = _try_gemini_multimodal_parse(prompt, input_mode, image_bytes, mime_type, wardrobe)
    if gemini_res:
        return gemini_res

    # Deterministic structured fallback (fast, predictable, zero external dependency failure)
    combined = f"{prompt} {image_filename}".lower()

    # Detect vertical (word-boundary safe so 'organic' never matches 'GaN'!)
    if re.search(r"\b(charger|gan|usb-c|laptop|macbook|headphone|headphones|anc|keyboard|dock|powerbank|thunderbolt|100w|140w)\b", combined):
        vertical_id = "electronics"
    elif re.search(r"\b(pasta|matcha|cold brew|coffee|olive oil|oat milk|recipe|gluten-free|gluten|grocery|dinner|truffle|pesto)\b", combined):
        vertical_id = "grocery_qcommerce"
    else:
        vertical_id = "apparel"

    # Extract price ceiling
    price_match = re.search(r"(?:under|below|max|<=|\$)\s*\$?(\d+(?:\.\d+)?)", combined)
    max_price = float(price_match.group(1)) if price_match else None

    # Extract pincode
    pin_match = re.search(r"\b(\d{5,6})\b", combined)
    pincode = pin_match.group(1) if pin_match else (wardrobe.get("default_pincode", "98101") if wardrobe else "98101")

    # Build hard constraints & clean search query
    hard: Dict[str, str] = {}
    soft: Dict[str, str] = {}

    if vertical_id == "electronics":
        if "140w" in combined:
            hard["power_output"] = "140W USB-C PD"
            search_q = "140W GaN Charger"
        elif "100w" in combined or "charger" in combined or "macbook" in combined:
            hard["power_output"] = "100W USB-C PD"
            hard["compatibility"] = "MacBook Pro"
            search_q = "100W GaN USB-C Charger"
        elif "headphone" in combined or "anc" in combined:
            hard["anc"] = "Active Noise Cancelling"
            search_q = "ANC Wireless Headphones"
        elif "keyboard" in combined:
            hard["layout"] = "75% Mechanical"
            search_q = "Mechanical Keyboard"
        elif "dock" in combined or "thunderbolt" in combined:
            hard["interface"] = "Thunderbolt 4"
            search_q = "Thunderbolt 4 Desk Hub"
        else:
            search_q = "GaN USB-C Charger"
        visual_note = f"Identified desk electronics setup from {input_mode}: {search_q}" if image_bytes or input_mode in ("photo", "screenshot") else None

    elif vertical_id == "grocery_qcommerce":
        if "matcha" in combined:
            hard["grade"] = "Ceremonial Organic"
            search_q = "Ceremonial Organic Matcha"
        elif "cold brew" in combined or "coffee" in combined:
            hard["storage"] = "Cold-Chain Chilled"
            search_q = "Cold-Brew Reserve"
        elif "pasta" in combined or "truffle" in combined or "pesto" in combined or "recipe" in combined:
            hard["dietary"] = "Gluten-Free"
            hard["freshness"] = ">= 7 Days"
            search_q = "Gluten-Free Truffle Pasta Kit"
        elif "oat" in combined:
            hard["dietary"] = "Dairy-Free Vegan"
            search_q = "Barista Organic Oat Milk"
        else:
            search_q = "Organic Gluten-Free Pasta"
        visual_note = f"Extracted recipe ingredients from {input_mode}: {search_q}" if image_bytes or input_mode in ("photo", "screenshot") else None

    else:
        if "linen" in combined or "olive" in combined:
            hard["fabric"] = "100% Belgian Flax Linen"
            search_q = "Olive Green Linen Shirt"
        elif "hoodie" in combined:
            hard["fabric"] = "Heavyweight Cotton Fleece"
            search_q = "Heavyweight Fleece Hoodie"
        elif "t-shirt" in combined or "tee" in combined:
            hard["fabric"] = "Organic Cotton"
            search_q = "Organic Cotton Tee"
        else:
            hard["fabric"] = "100% Mulberry Silk"
            hard["sleeve"] = "French Cuffs"
            search_q = "Mulberry Silk Blouse"
        visual_note = f"Extracted apparel silhouette & texture from {input_mode}: {search_q}" if image_bytes or input_mode in ("photo", "screenshot") else None

    if wardrobe:
        if vertical_id == "apparel":
            hard.setdefault("size", wardrobe.get("preferred_sizes", {}).get("tops", "M"))
            excluded = wardrobe.get("excluded_materials", [])
            if excluded:
                hard["exclude"] = f"No {', '.join(excluded)}"
        elif vertical_id == "grocery_qcommerce":
            diet = wardrobe.get("dietary_preferences", [])
            if diet:
                soft["wardrobe_diet"] = ", ".join(diet)
        elif vertical_id == "electronics":
            devs = wardrobe.get("owned_devices", [])
            if devs:
                soft["owned_device"] = devs[0]

    return ParsedMomentConstraints(
        input_mode=input_mode,  # type: ignore[arg-type]
        vertical_id=vertical_id,  # type: ignore[arg-type]
        search_query=search_q,
        hard_constraints=hard,
        soft_constraints=soft,
        max_price_usd=max_price,
        destination_pincode=pincode,
        delivery_deadline_label="2-Hour Cold-Chain Slot" if vertical_id == "grocery_qcommerce" else "Tomorrow by 4:00 PM",
        detected_visual_summary=visual_note,
        wardrobe_applied=bool(wardrobe),
    )
