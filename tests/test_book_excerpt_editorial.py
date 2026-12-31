#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.book_excerpt_editorial import editorial_excerpt_quality


def test_little_book_dedication_is_filler():
    dedic = (
        "To Paul A. Samuelson, professor of economics at Massachusetts Institute of "
        "Technology, Nobel Laureate, investment sage."
    )
    assert editorial_excerpt_quality(dedic) == "filler"


def test_one_up_garbled_encoding_stays_substantive():
    garbled = (
        "1FUFS -ZODI JT BNFSJDBT OVNCFSPOF POOFZ NBOBHFS )JT NBOUSB \"WFSBHF "
        "JOWFTUPST DBO CFDPNF FYQFSUT JO UIFJS PXO GJFME"
    )
    assert (
        editorial_excerpt_quality(
            garbled,
            book_name="One Up On Wall Street",
            chunk_id="a346183eeeee",
        )
        == "substantive"
    )


def test_intro_index_fund_prose_is_substantive():
    text = (
        "The winning strategy is to own all of the nation's publicly held businesses "
        "at very low cost. The best way is buying an index fund and holding it forever."
    )
    assert editorial_excerpt_quality(text) == "substantive"