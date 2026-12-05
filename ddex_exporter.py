from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List
import xml.dom.minidom as minidom
import xml.etree.ElementTree as ET


def generate_ddex_ern_xml(
    release: Dict[str, Any],
    tracks: List[Dict[str, Any]],
    sender_name: str = "SoundBridge Distribution",
    sender_dpid: str = "PADPIDA2026010101A",
) -> str:
    """
    Generate a DDEX ERN 4.3 NewReleaseMessage XML manifest for DSP / aggregator ingestion.
    """
    ns = "http://ddex.net/xml/ern/43"
    ET.register_namespace("ern", ns)

    root = ET.Element(
        f"{{{ns}}}NewReleaseMessage",
        attrib={
            "ReleaseProfileVersionId": "Audio",
            "AvsVersionId": "3",
            "LanguageAndScriptCode": release.get("language") or "en",
        },
    )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    msg_id = f"SB-{release.get('id', 'REL')}-{int(datetime.now(timezone.utc).timestamp())}"

    # 1. MessageHeader
    header = ET.SubElement(root, "MessageHeader")
    ET.SubElement(header, "MessageId").text = msg_id
    sender = ET.SubElement(header, "MessageSender")
    ET.SubElement(sender, "PartyId").text = sender_dpid
    sender_pname = ET.SubElement(sender, "PartyName")
    ET.SubElement(sender_pname, "FullName").text = sender_name

    recipient = ET.SubElement(header, "MessageRecipient")
    ET.SubElement(recipient, "PartyId").text = "PADPIDA_DSP_TARGET"
    rec_pname = ET.SubElement(recipient, "PartyName")
    ET.SubElement(rec_pname, "FullName").text = ", ".join(release.get("dsps") or ["DSP"])

    ET.SubElement(header, "MessageCreatedDateTime").text = now_iso
    ET.SubElement(header, "MessageControlType").text = "LiveMessage"

    # 2. PartyList
    party_list = ET.SubElement(root, "PartyList")
    artist_party = ET.SubElement(party_list, "Party")
    ET.SubElement(artist_party, "PartyReference").text = "P_PRIMARY_ARTIST"
    ap_name = ET.SubElement(artist_party, "PartyName")
    ET.SubElement(ap_name, "FullName").text = release.get("artist_name") or "Unknown Artist"

    label_party = ET.SubElement(party_list, "Party")
    ET.SubElement(label_party, "PartyReference").text = "P_LABEL"
    lp_name = ET.SubElement(label_party, "PartyName")
    ET.SubElement(lp_name, "FullName").text = release.get("record_label") or "Independent"

    # 3. ResourceList (SoundRecordings + Cover Image)
    resource_list = ET.SubElement(root, "ResourceList")
    for idx, track in enumerate(tracks, start=1):
        sr = ET.SubElement(resource_list, "SoundRecording")
        ET.SubElement(sr, "ResourceReference").text = f"A{idx}"
        ET.SubElement(sr, "Type").text = "MusicalWorkSoundRecording"

        sr_id = ET.SubElement(sr, "ResourceId")
        ET.SubElement(sr_id, "ISRC").text = track.get("isrc") or f"USSB126{idx:05d}"

        display_title = ET.SubElement(sr, "DisplayTitleText")
        display_title.text = track.get("title") or f"Track {idx}"

        display_artist = ET.SubElement(sr, "DisplayArtistName")
        display_artist.text = track.get("artist_name") or release.get("artist_name") or "Unknown Artist"

        dur_sec = int(track.get("duration_sec") or 180)
        mins, secs = divmod(dur_sec, 60)
        ET.SubElement(sr, "Duration").text = f"PT{mins}M{secs}S"

        ET.SubElement(sr, "ParentalWarningType").text = (
            "Explicit" if track.get("explicit") else "NotExplicit"
        )

        tech = ET.SubElement(sr, "TechnicalDetails")
        ET.SubElement(tech, "TechnicalResourceDetailsReference").text = f"T{idx}"
        file_el = ET.SubElement(tech, "File")
        ET.SubElement(file_el, "URI").text = track.get("audio_filename") or f"track_{idx}.wav"

    # Cover Art Image resource
    img = ET.SubElement(resource_list, "Image")
    ET.SubElement(img, "ResourceReference").text = "A_COVER"
    ET.SubElement(img, "Type").text = "FrontCoverImage"
    img_tech = ET.SubElement(img, "TechnicalDetails")
    ET.SubElement(img_tech, "TechnicalResourceDetailsReference").text = "T_COVER"
    img_file = ET.SubElement(img_tech, "File")
    ET.SubElement(img_file, "URI").text = release.get("cover_filename") or "cover_3000x3000.png"

    # 4. ReleaseList
    release_list = ET.SubElement(root, "ReleaseList")
    main_rel = ET.SubElement(release_list, "Release")
    ET.SubElement(main_rel, "ReleaseReference").text = "R0"
    rel_type_map = {"single": "Single", "ep": "EP", "album": "Album"}
    ET.SubElement(main_rel, "ReleaseType").text = rel_type_map.get(
        (release.get("release_type") or "single").lower(), "Single"
    )
    rel_id = ET.SubElement(main_rel, "ReleaseId")
    ET.SubElement(rel_id, "ICPN").text = release.get("upc") or "000000000000"

    ET.SubElement(main_rel, "DisplayTitleText").text = release.get("title") or "Untitled Release"
    ET.SubElement(main_rel, "DisplayArtistName").text = release.get("artist_name") or "Unknown Artist"
    ET.SubElement(main_rel, "ReleaseLabelReference").text = "P_LABEL"

    genre = ET.SubElement(main_rel, "Genre")
    ET.SubElement(genre, "GenreText").text = release.get("genre") or "Pop"

    ET.SubElement(main_rel, "OriginalReleaseDate").text = (release.get("release_date") or "")[:10]
    ET.SubElement(main_rel, "ParentalWarningType").text = (
        "Explicit" if release.get("explicit") else "NotExplicit"
    )

    res_group = ET.SubElement(main_rel, "ResourceGroup")
    for idx in range(1, len(tracks) + 1):
        item = ET.SubElement(res_group, "ResourceGroupContentItem")
        ET.SubElement(item, "SequenceNumber").text = str(idx)
        ET.SubElement(item, "ReleaseResourceReference").text = f"A{idx}"
    linked_img = ET.SubElement(res_group, "LinkedReleaseResourceReference")
    linked_img.text = "A_COVER"

    # 5. DealList
    deal_list = ET.SubElement(root, "DealList")
    rel_deal = ET.SubElement(deal_list, "ReleaseDeal")
    ET.SubElement(rel_deal, "DealReleaseReference").text = "R0"
    deal = ET.SubElement(rel_deal, "Deal")
    terms = ET.SubElement(deal, "DealTerms")
    ET.SubElement(terms, "TerritoryCode").text = release.get("territories") or "Worldwide"
    ET.SubElement(terms, "CommercialModelType").text = "SubscriptionModel"
    ET.SubElement(terms, "UseType").text = "OnDemandStream"
    validity = ET.SubElement(terms, "ValidityPeriod")
    ET.SubElement(validity, "StartDate").text = (release.get("release_date") or "")[:10]

    raw_xml = ET.tostring(root, encoding="utf-8")
    parsed = minidom.parseString(raw_xml)
    return parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
