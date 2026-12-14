"""15 synthetic OCR text dumps (already redacted) with their exact expected parse.

They imitate common checkout layouts; they are not copies of any platform's screens.
Each expected fee is (fee_type, amount_paise, waived).
"""

from typing import Any

FIXTURES: list[dict[str, Any]] = [
    {
        "name": "blinkit_basic_small_cart",
        "platform": "blinkit",
        "text": """blinkit
Delivery in 9 minutes
Amul Taaza Toned Fresh Milk 500 ml  2 x ₹29  ₹58
Britannia Brown Bread 400 g  ₹50
Bill details
Items total ₹108
Delivery charge ₹30
Handling charge ₹9
Small cart charge ₹30
Grand total ₹177""",
        "item_total": 10800,
        "items": 2,
        "fees": [("delivery", 3000, False), ("handling", 900, False), ("small_cart", 3000, False)],
        "discounts": [],
        "grand_total": 17700,
        "consistent": True,
    },
    {
        "name": "blinkit_free_delivery_strike",
        "platform": "blinkit",
        "text": """blinkit
Aashirvaad Shudh Chakki Atta 5 kg  ₹285
Tata Salt 1 kg  ₹28
Bill details
Items total ₹313
Delivery charge ₹30 FREE
Handling charge ₹9
Grand total ₹322""",
        "item_total": 31300,
        "items": 2,
        "fees": [("delivery", 3000, True), ("handling", 900, False)],
        "discounts": [],
        "grand_total": 32200,
        "consistent": True,
    },
    {
        "name": "zepto_late_night",
        "platform": "zepto",
        "text": """Zepto
Cart
2 x Maggi 2-Minute Masala Noodles 70 g  ₹28
Lay's Magic Masala 52 g  ₹20
Item Total ₹48
Delivery Fee ₹30
Late Night Fee ₹35
To Pay ₹113""",
        "item_total": 4800,
        "items": 2,
        "fees": [("delivery", 3000, False), ("late_night", 3500, False)],
        "discounts": [],
        "grand_total": 11300,
        "consistent": True,
    },
    {
        "name": "zepto_pass_coupon",
        "platform": "zepto",
        "text": """Zepto Pass member
Amul Butter 500 g  ₹285
Fortune Sunlite Refined Sunflower Oil 1 L  ₹165
Item Total ₹450
Delivery Fee ₹30 ₹0
Coupon WELCOME50 -₹50
To Pay ₹400""",
        "item_total": 45000,
        "items": 2,
        "fees": [("delivery", 3000, True)],
        "discounts": [5000],
        "grand_total": 40000,
        "consistent": True,
        "membership": "zepto pass",
    },
    {
        "name": "instamart_gst_handling",
        "platform": "instamart",
        "text": """Swiggy Instamart
Mother Dairy Classic Curd 400 g  ₹45
Amul Masti Dahi 400 g  ₹40
Bill Details
Item Total ₹85
Delivery Partner Fee ₹30
Handling Fee ₹12
Small Cart Fee ₹20
GST and Charges ₹7.56
To Pay ₹154.56""",
        "item_total": 8500,
        "items": 2,
        "fees": [
            ("delivery", 3000, False),
            ("handling", 1200, False),
            ("small_cart", 2000, False),
            ("gst", 756, False),
        ],
        "discounts": [],
        "grand_total": 15456,
        "consistent": True,
    },
    {
        "name": "instamart_rain",
        "platform": "instamart",
        "text": """Instamart
Tata Tea Gold 500 g  ₹310
Bill Details
Item Total ₹310
Delivery Partner Fee FREE
Handling Fee ₹12
Rain Fee ₹25
To Pay ₹347""",
        "item_total": 31000,
        "items": 1,
        "fees": [("delivery", 0, True), ("handling", 1200, False), ("rain", 2500, False)],
        "discounts": [],
        "grand_total": 34700,
        "consistent": True,
    },
    {
        "name": "bbnow_rs_format",
        "platform": "bb_now",
        "text": """bigbasket BB Now
Dabur Honey 500 g  Rs. 225
Kissan Mixed Fruit Jam 500 g  Rs. 170
Payment Summary
Sub Total Rs. 395
Delivery Charges Rs. 0
Handling Charges Rs. 8
Total Rs. 403""",
        "item_total": 39500,
        "items": 2,
        "fees": [("delivery", 0, True), ("handling", 800, False)],
        "discounts": [],
        "grand_total": 40300,
        "consistent": True,
    },
    {
        "name": "flipkart_minutes_thousands",
        "platform": "flipkart_minutes",
        "text": """Flipkart Minutes
Saffola Gold Pro Oil 1 L  4 x ₹215  ₹860
Daawat Rozana Basmati Rice 5 kg  ₹449
Price Details
Item Total ₹1,309.00
Delivery Fee FREE
Platform Fee ₹3
Total Amount ₹1,312.00""",
        "item_total": 130900,
        "items": 2,
        "fees": [("delivery", 0, True), ("platform", 300, False)],
        "discounts": [],
        "grand_total": 131200,
        "consistent": True,
    },
    {
        "name": "amazon_now_prime",
        "platform": "amazon_now",
        "text": """Amazon Now
Prime member: free delivery above ₹99
Nescafe Classic Instant Coffee 100 g  ₹345
Order Summary
Items ₹345
Delivery ₹0
Order Total ₹345""",
        "item_total": 34500,
        "items": 1,
        "fees": [("delivery", 0, True)],
        "discounts": [],
        "grand_total": 34500,
        "consistent": True,
        "membership": "prime",
    },
    {
        "name": "jiomart_discount_savings",
        "platform": "jiomart",
        "text": """JioMart
Surf Excel Easy Wash 1 kg  ₹140
Vim Dishwash Bar 3 x 200 g  ₹60
Bill Details
Cart Value ₹200
Product Discount -₹20
Delivery Fee ₹25
Amount Payable ₹205""",
        "item_total": 20000,
        "items": 2,
        "fees": [("delivery", 2500, False)],
        "discounts": [2000],
        "grand_total": 20500,
        "consistent": True,
    },
    {
        "name": "dmart_min_order",
        "platform": "dmart_ready",
        "text": """DMart Ready
Tata Sampann Toor Dal 1 kg  2 x ₹165  ₹330
India Gate Basmati Rice Classic 1 kg  ₹210
Bill Summary
Sub Total ₹540
Delivery Charges ₹49
Total Payable ₹589""",
        "item_total": 54000,
        "items": 2,
        "fees": [("delivery", 4900, False)],
        "discounts": [],
        "grand_total": 58900,
        "consistent": True,
    },
    {
        "name": "blinkit_surge_and_packaging",
        "platform": "blinkit",
        "text": """blinkit
Coca-Cola 750 ml  ₹40
Kurkure Masala Munch 90 g  ₹20
Bill details
Items total ₹60
Delivery charge ₹30
Handling charge ₹9
High demand surge ₹20
Packaging fee ₹5
Grand total ₹124""",
        "item_total": 6000,
        "items": 2,
        "fees": [
            ("delivery", 3000, False),
            ("handling", 900, False),
            ("surge", 2000, False),
            ("packaging", 500, False),
        ],
        "discounts": [],
        "grand_total": 12400,
        "consistent": True,
    },
    {
        "name": "zepto_broken_total",
        "platform": "zepto",
        "text": """Zepto
Amul Fresh Paneer 200 g  ₹95
Item Total ₹95
Delivery Fee ₹30
Handling Fee ₹15
To Pay ₹160""",
        "item_total": 9500,
        "items": 1,
        "fees": [("delivery", 3000, False), ("handling", 1500, False)],
        "discounts": [],
        "grand_total": 16000,
        "consistent": False,
    },
    {
        "name": "unknown_platform_bare_amounts",
        "platform": None,
        "text": """Your order
Parle-G Gold Biscuits 1 kg  ₹130
Bill details
Item total 130
Delivery fee 25
Handling fee 5
Grand total 160""",
        "item_total": 13000,
        "items": 1,
        "fees": [("delivery", 2500, False), ("handling", 500, False)],
        "discounts": [],
        "grand_total": 16000,
        "consistent": True,
    },
    {
        "name": "instamart_tip_and_offer",
        "platform": "instamart",
        "text": """Swiggy Instamart
Swiggy One member
Haldiram's Aloo Bhujia 400 g  ₹110
Bill Details
Item Total ₹110
Delivery Partner Fee ₹30 FREE
Handling Fee ₹12
Delivery Tip ₹20
Offer Applied -₹10
To Pay ₹132""",
        "item_total": 11000,
        "items": 1,
        "fees": [("delivery", 3000, True), ("handling", 1200, False), ("other", 2000, False)],
        "discounts": [1000],
        "grand_total": 13200,
        "consistent": True,
        "membership": "swiggy one",
    },
]
