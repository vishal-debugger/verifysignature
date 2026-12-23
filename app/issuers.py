"""Curated directory of Indian government & CCA-signed PDF issuers plus optional anonymized stats."""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssuerEntry:
    id: str
    code: str
    name: str
    short_name: str
    category: str  # "central" | "state" | "tax_business" | "identity_transport"
    category_label: str
    documents: list[str]
    source_note: str
    official_url: str
    official_domain: str
    password_hint: str | None = None
    cca_compliant: bool = True
    quirk_note: str | None = None
    match_keywords: tuple[str, ...] = ()

    def to_dict(self, stats: dict[str, int] | None = None) -> dict[str, Any]:
        data = asdict(self)
        data.pop("match_keywords", None)
        if stats and stats.get("checked", 0) > 0:
            checked = stats["checked"]
            passed = stats["passed"]
            data["checked_count"] = checked
            data["passed_count"] = passed
            data["pass_rate_pct"] = round((passed / checked) * 100)
        else:
            data["checked_count"] = 0
            data["passed_count"] = 0
            data["pass_rate_pct"] = None
        return data


ISSUERS: list[IssuerEntry] = [
    IssuerEntry(
        id="uidai",
        code="UIDAI",
        name="Unique Identification Authority of India (UIDAI)",
        short_name="UIDAI · e-Aadhaar",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["e-Aadhaar", "PVC / Masked Aadhaar PDF"],
        source_note="Genuine copies come from myaadhaar.uidai.gov.in.",
        official_url="https://myaadhaar.uidai.gov.in/",
        official_domain="myaadhaar.uidai.gov.in",
        password_hint="8-character password: first 4 letters of your name in CAPITALS + 4-digit birth year (e.g. RAVI1995).",
        match_keywords=("unique identification authority", "uidai"),
    ),
    IssuerEntry(
        id="digilocker",
        code="DL",
        name="DigiLocker (National e-Governance Division)",
        short_name="DigiLocker",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["DigiLocker Issued Document PDFs", "Marksheets", "Driving Licence / RC PDFs"],
        source_note="Genuine copies come from digilocker.gov.in.",
        official_url="https://www.digilocker.gov.in/",
        official_domain="digilocker.gov.in",
        match_keywords=("digilocker", "national e-governance division", "negd"),
    ),
    IssuerEntry(
        id="eci",
        code="EC",
        name="Election Commission of India (ECI)",
        short_name="ECI · e-EPIC",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["e-EPIC Voter ID Card"],
        source_note="Genuine copies come from voters.eci.gov.in.",
        official_url="https://voters.eci.gov.in/",
        official_domain="voters.eci.gov.in",
        match_keywords=("election commission", "e-epic", "eci"),
    ),
    IssuerEntry(
        id="incometax",
        code="IT",
        name="Income Tax Department, India",
        short_name="Income Tax · e-PAN / ITR-V",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["e-PAN Card", "ITR-V Acknowledgement", "Intimation u/s 143(1)"],
        source_note="Genuine copies come from incometax.gov.in, Protean (NSDL), or UTIITSL.",
        official_url="https://www.incometax.gov.in/",
        official_domain="incometax.gov.in",
        password_hint="For e-PAN PDFs, password is usually your full date of birth as DDMMYYYY.",
        match_keywords=("income tax", "protean", "nsdl e-gov", "utiitsl", "centralized processing centre"),
    ),
    IssuerEntry(
        id="gstn",
        code="GSTN",
        name="Goods and Services Tax Network (GSTN)",
        short_name="GSTN",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["GST Registration Certificate (REG-06)", "GST Orders & Notices"],
        source_note="Genuine copies come from the official GST portal (gst.gov.in).",
        official_url="https://www.gst.gov.in/",
        official_domain="gst.gov.in",
        match_keywords=("goods and services tax", "gstn"),
    ),
    IssuerEntry(
        id="traces",
        code="FT",
        name="TRACES (TDS Reconciliation Analysis and Correction Enabling System)",
        short_name="TRACES · Form 16",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Form 16 (Part A & Part B)", "Form 16A", "Form 26AS"],
        source_note="Genuine copies come from tdscpc.gov.in via your employer or deductor.",
        official_url="https://www.tdscpc.gov.in/",
        official_domain="tdscpc.gov.in",
        match_keywords=("traces", "tdscpc", "tds central processing"),
    ),
    IssuerEntry(
        id="cbic",
        code="CBIC",
        name="Central Board of Indirect Taxes and Customs (CBIC)",
        short_name="CBIC",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Customs Orders", "ICEGATE Documents", "Indirect Tax Certificates"],
        source_note="Genuine copies come from cbic.gov.in or icegate.gov.in.",
        official_url="https://www.cbic.gov.in/",
        official_domain="cbic.gov.in",
        match_keywords=("cbic", "central board of indirect taxes", "icegate"),
    ),
    IssuerEntry(
        id="mca",
        code="MCA",
        name="Ministry of Corporate Affairs (MCA)",
        short_name="MCA",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Certificate of Incorporation", "LLP Registration", "DIN / ROC Filings"],
        source_note="Genuine copies come from mca.gov.in.",
        official_url="https://www.mca.gov.in/",
        official_domain="mca.gov.in",
        match_keywords=("ministry of corporate affairs", "registrar of companies"),
    ),
    IssuerEntry(
        id="parivahan",
        code="VP",
        name="VAHAN / Sarathi (Ministry of Road Transport & Highways via NIC)",
        short_name="Parivahan · VAHAN / Sarathi",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["Vehicle Permit", "Fitness Certificate", "DL / RC Extracts & Fee Receipts"],
        source_note="Genuine copies come from parivahan.gov.in / vahan.parivahan.gov.in.",
        official_url="https://parivahan.gov.in/",
        official_domain="parivahan.gov.in",
        match_keywords=("vahan", "sarathi", "parivahan", "road transport"),
    ),
    IssuerEntry(
        id="passport_seva",
        code="PS",
        name="Passport Seva (Ministry of External Affairs, India)",
        short_name="Passport Seva · MEA",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["Police Clearance Certificate (PCC)", "Surrender Certificate", "Application Receipts"],
        source_note="Genuine copies come from passportindia.gov.in.",
        official_url="https://www.passportindia.gov.in/",
        official_domain="passportindia.gov.in",
        match_keywords=("passport seva", "passportindia", "ministry of external affairs"),
    ),
    IssuerEntry(
        id="epfo",
        code="EPFO",
        name="Employees' Provident Fund Organisation (EPFO)",
        short_name="EPFO · PF / PPO",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["e-PPO (Pension Payment Order)", "UAN Member Passbook", "PF Claim Orders"],
        source_note="Genuine copies come from epfindia.gov.in or unifiedportal-mem.epfindia.gov.in.",
        official_url="https://www.epfindia.gov.in/",
        official_domain="epfindia.gov.in",
        match_keywords=("epfo", "employees provident fund", "employees' provident fund", "epfindia"),
    ),
    IssuerEntry(
        id="esic",
        code="ESIC",
        name="Employees' State Insurance Corporation (ESIC)",
        short_name="ESIC · e-Pehchan",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["e-Pehchan Card", "ESIC Insured Person Certificates"],
        source_note="Genuine copies come from esic.gov.in.",
        official_url="https://www.esic.gov.in/",
        official_domain="esic.gov.in",
        match_keywords=("esic", "employees state insurance", "employees' state insurance"),
    ),
    IssuerEntry(
        id="crs_rgi",
        code="CRS",
        name="Civil Registration System (Office of the Registrar General, India)",
        short_name="CRS · Birth & Death",
        category="identity_transport",
        category_label="Identity & Citizen Services",
        documents=["Digital Birth Certificate", "Digital Death Certificate"],
        source_note="Genuine copies come from dc.crsorgi.gov.in or state municipal registrars.",
        official_url="https://dc.crsorgi.gov.in/",
        official_domain="dc.crsorgi.gov.in",
        match_keywords=("crsorgi", "civil registration", "registrar general of india"),
    ),
    IssuerEntry(
        id="dgft",
        code="DGFT",
        name="Directorate General of Foreign Trade (DGFT)",
        short_name="DGFT · IEC",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Importer-Exporter Code (IEC) Certificate", "RCMC & Export Authorisations"],
        source_note="Genuine copies come from dgft.gov.in.",
        official_url="https://www.dgft.gov.in/",
        official_domain="dgft.gov.in",
        match_keywords=("dgft", "directorate general of foreign trade"),
    ),
    IssuerEntry(
        id="fssai",
        code="FSSAI",
        name="Food Safety and Standards Authority of India (FSSAI / FoSCoS)",
        short_name="FSSAI · FoSCoS",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["FSSAI Registration Certificate", "State & Central Food Business Licence"],
        source_note="Genuine copies come from foscos.fssai.gov.in.",
        official_url="https://foscos.fssai.gov.in/",
        official_domain="foscos.fssai.gov.in",
        match_keywords=("fssai", "foscos", "food safety and standards"),
    ),
    IssuerEntry(
        id="gem",
        code="GeM",
        name="Government e-Marketplace (GeM)",
        short_name="GeM Portal",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["GeM Contract Orders", "Seller Registration & CRAC Receipts"],
        source_note="Genuine copies come from gem.gov.in.",
        official_url="https://gem.gov.in/",
        official_domain="gem.gov.in",
        match_keywords=("government e-marketplace", "gem.gov"),
    ),
    IssuerEntry(
        id="cppp_gepnic",
        code="CPP",
        name="Central Public Procurement Portal / GePNIC & PFMS",
        short_name="CPPP · GePNIC / PFMS",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Sanction Orders", "Tender Award Summaries", "PFMS Payment Advice"],
        source_note="Genuine copies come from eprocure.gov.in or pfms.nic.in.",
        official_url="https://eprocure.gov.in/",
        official_domain="eprocure.gov.in",
        match_keywords=("gepnic", "eprocure", "pfms", "public procurement"),
    ),
    IssuerEntry(
        id="dgca",
        code="DGCA",
        name="Directorate General of Civil Aviation (DGCA)",
        short_name="DGCA · eGCA",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Pilot Licences", "Medical Assessments", "eGCA Approvals"],
        source_note="Genuine copies come from dgca.gov.in (eGCA portal).",
        official_url="https://www.dgca.gov.in/",
        official_domain="dgca.gov.in",
        match_keywords=("directorate general of civil aviation", "dgca", "egca"),
    ),
    IssuerEntry(
        id="dgt",
        code="DGT",
        name="Directorate General of Training (DGT / Skill India Digital)",
        short_name="DGT · NCVT / ITI",
        category="central",
        category_label="Central Government & Regulators",
        documents=["ITI / NTC Certificates", "Consolidated Marksheets"],
        source_note="Genuine copies come from dgt.gov.in or Skill India Digital.",
        official_url="https://www.dgt.gov.in/",
        official_domain="dgt.gov.in",
        match_keywords=("directorate general of training", "ncvt", "skill india"),
    ),
    IssuerEntry(
        id="nielit",
        code="NL",
        name="NIELIT (National Institute of Electronics & Information Technology)",
        short_name="NIELIT",
        category="central",
        category_label="Central Government & Regulators",
        documents=["CCC / O-Level / A-Level Digital Certificates"],
        source_note="Genuine copies come from student.nielit.gov.in.",
        official_url="https://www.nielit.gov.in/",
        official_domain="nielit.gov.in",
        match_keywords=("nielit", "national institute of electronics"),
    ),
    IssuerEntry(
        id="eic",
        code="EIC",
        name="Export Inspection Council / Export Inspection Agency",
        short_name="EIC / EIA",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Health Certificate", "Certificate of Inspection", "Certificate of Origin"],
        source_note="Genuine copies come from eicindia.gov.in.",
        official_url="https://www.eicindia.gov.in/",
        official_domain="eicindia.gov.in",
        match_keywords=("export inspection", "eicindia"),
    ),
    IssuerEntry(
        id="cbse",
        code="CBSE",
        name="Central Board of Secondary Education (CBSE)",
        short_name="CBSE · Academic PDFs",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Class X / XII Digital Marksheets", "Migration Certificates", "Passing Certificates"],
        source_note="Genuine copies come from results.cbse.nic.in or DigiLocker.",
        official_url="https://www.cbse.gov.in/",
        official_domain="cbse.gov.in",
        match_keywords=("cbse", "central board of secondary education"),
    ),
    IssuerEntry(
        id="nta",
        code="NTA",
        name="National Testing Agency (NTA)",
        short_name="NTA · Scorecards",
        category="central",
        category_label="Central Government & Regulators",
        documents=["JEE Main / NEET UG Scorecards", "CUET & UGC-NET Certificates"],
        source_note="Genuine copies come from nta.ac.in or examinationservices.nic.in.",
        official_url="https://www.nta.ac.in/",
        official_domain="nta.ac.in",
        match_keywords=("national testing agency", "nta.ac"),
    ),
    IssuerEntry(
        id="nha_cghs",
        code="NHA",
        name="National Health Authority (Ayushman Bharat / CGHS)",
        short_name="NHA · Ayushman / CGHS",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Ayushman Card PDF", "CGHS Beneficiary Cards"],
        source_note="Genuine copies come from beneficiary.nha.gov.in or cghs.gov.in.",
        official_url="https://nha.gov.in/",
        official_domain="nha.gov.in",
        match_keywords=("national health authority", "ayushman", "cghs"),
    ),
    IssuerEntry(
        id="nmc",
        code="NMC",
        name="National Medical Commission (NMC) & Medical Councils",
        short_name="NMC · Medical Reg.",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Doctor Registration Certificates", "Good Standing Certificates"],
        source_note="Genuine copies come from nmc.org.in.",
        official_url="https://www.nmc.org.in/",
        official_domain="nmc.org.in",
        match_keywords=("national medical commission", "medical council"),
    ),
    IssuerEntry(
        id="tn_edistrict",
        code="TN",
        name="Tamil Nadu e-Governance Agency (TNeGA / TN e-District)",
        short_name="Tamil Nadu e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Community Certificate", "Income Certificate", "Nativity Certificate", "First Graduate Certificate"],
        source_note="Genuine copies come from tnedistrict.tn.gov.in or Tamil Nadu e-Sevai.",
        official_url="https://tnedistrict.tn.gov.in/",
        official_domain="tnedistrict.tn.gov.in",
        match_keywords=("tamil nadu", "tnega", "tnedistrict"),
    ),
    IssuerEntry(
        id="up_edistrict",
        code="UP",
        name="Uttar Pradesh e-District (CeG / NIC UP)",
        short_name="UP e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Caste Certificate", "Income Certificate", "Domicile (Niwas) Certificate"],
        source_note="Genuine copies come from edistrict.up.gov.in.",
        official_url="https://edistrict.up.gov.in/",
        official_domain="edistrict.up.gov.in",
        match_keywords=("uttar pradesh", "edistrict.up", "up e-district"),
    ),
    IssuerEntry(
        id="mh_aaplesarkar",
        code="MH",
        name="Maharashtra e-District / Aaple Sarkar & BARTI / CIDCO",
        short_name="Maharashtra · Aaple Sarkar / BARTI",
        category="state",
        category_label="State Governments & e-District",
        documents=["Caste Validity (BARTI)", "Income / Domicile Certificates", "CIDCO Approvals"],
        source_note="Genuine copies come from aaplesarkar.mahaonline.gov.in or barti.in.",
        official_url="https://aaplesarkar.mahaonline.gov.in/",
        official_domain="aaplesarkar.mahaonline.gov.in",
        match_keywords=("maharashtra", "barti", "cidco", "aaple sarkar"),
    ),
    IssuerEntry(
        id="ap_gramasachivalayam",
        code="AP",
        name="Andhra Pradesh Meeseva / Grama Ward Sachivalayam & BIEAP",
        short_name="Andhra Pradesh · Meeseva / BIEAP",
        category="state",
        category_label="State Governments & e-District",
        documents=["Caste / Income / Residence Certificates", "BIEAP Intermediate Certificates"],
        source_note="Genuine copies come from ap.meeseva.gov.in or bie.ap.gov.in.",
        official_url="https://bie.ap.gov.in/",
        official_domain="bie.ap.gov.in",
        match_keywords=("andhra pradesh", "meeseva", "bieap", "board of intermediate"),
    ),
    IssuerEntry(
        id="ts_meeseva",
        code="TS",
        name="Telangana Meeseva / TSTS",
        short_name="Telangana Meeseva",
        category="state",
        category_label="State Governments & e-District",
        documents=["Caste, Income & Birth/Death Certificates", "Land / Municipal Extracts"],
        source_note="Genuine copies come from ts.meeseva.telangana.gov.in.",
        official_url="https://ts.meeseva.telangana.gov.in/",
        official_domain="ts.meeseva.telangana.gov.in",
        match_keywords=("telangana", "tsts"),
    ),
    IssuerEntry(
        id="wb_edistrict",
        code="WB",
        name="West Bengal e-District",
        short_name="West Bengal e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Income, Domicile & Caste Certificates", "Trade Licences"],
        source_note="Genuine copies come from edistrict.wb.gov.in.",
        official_url="https://edistrict.wb.gov.in/",
        official_domain="edistrict.wb.gov.in",
        match_keywords=("west bengal", "wb.gov"),
    ),
    IssuerEntry(
        id="rj_emitra",
        code="RJ",
        name="Rajasthan e-Mitra / RajComp Info Services",
        short_name="Rajasthan · e-Mitra",
        category="state",
        category_label="State Governments & e-District",
        documents=["Bonafide Residence", "Caste & Income Certificates", "Jan Aadhaar PDFs"],
        source_note="Genuine copies come from emitra.rajasthan.gov.in.",
        official_url="https://emitra.rajasthan.gov.in/",
        official_domain="emitra.rajasthan.gov.in",
        match_keywords=("rajcomp", "rajasthan", "emitra"),
    ),
    IssuerEntry(
        id="gj_digital",
        code="GJ",
        name="Digital Gujarat / FDCA Gujarat / GIDC",
        short_name="Gujarat · Digital Gujarat / FDCA",
        category="state",
        category_label="State Governments & e-District",
        documents=["Citizen Certificates", "FDCA XLN/COSMLA Licences", "GIDC Allotment Letters"],
        source_note="Genuine copies come from digitalgujarat.gov.in or xln.gujarat.gov.in.",
        official_url="https://www.digitalgujarat.gov.in/",
        official_domain="digitalgujarat.gov.in",
        match_keywords=("gujarat", "gidc", "fdca"),
    ),
    IssuerEntry(
        id="jk_serviceplus",
        code="JK",
        name="Jammu & Kashmir ServicePlus / JanSugam (NIC J&K)",
        short_name="J&K · ServicePlus",
        category="state",
        category_label="State Governments & e-District",
        documents=["Domicile Certificate", "Category (RBA / SC / ST) Certificate", "Income & Marriage Certificates"],
        source_note="Genuine copies come from serviceonline.gov.in or jansugam.jk.gov.in.",
        official_url="https://jansugam.jk.gov.in/",
        official_domain="jansugam.jk.gov.in",
        match_keywords=("jammu and kashmir", "jammu & kashmir", "jansugam", "jk.gov", "serviceplus"),
    ),
    IssuerEntry(
        id="br_rtps",
        code="BR",
        name="Bihar RTPS / ServicePlus (Bihar Prashasnik Sudhar Mission)",
        short_name="Bihar · RTPS / ServicePlus",
        category="state",
        category_label="State Governments & e-District",
        documents=["Jati (Caste) Certificate", "Aay (Income) Certificate", "Niwas (Residence) & OBC NCL"],
        source_note="Genuine copies come from serviceonline.bihar.gov.in.",
        official_url="https://serviceonline.bihar.gov.in/",
        official_domain="serviceonline.bihar.gov.in",
        match_keywords=("bihar", "rtps", "serviceonline.bihar"),
    ),
    IssuerEntry(
        id="mp_edistrict",
        code="MP",
        name="Madhya Pradesh e-District / Lok Seva Kendra",
        short_name="MP e-District · Lok Seva",
        category="state",
        category_label="State Governments & e-District",
        documents=["Mool Niwasi (Domicile)", "Jati (Caste)", "Aay (Income) Certificates"],
        source_note="Genuine copies come from mpedistrict.gov.in.",
        official_url="https://mpedistrict.gov.in/",
        official_domain="mpedistrict.gov.in",
        match_keywords=("madhya pradesh", "mpedistrict", "lok seva"),
    ),
    IssuerEntry(
        id="dl_edistrict",
        code="DLH",
        name="Delhi e-District (Government of NCT of Delhi)",
        short_name="Delhi e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Domicile, Caste & Income Certificates", "EWS & Birth/Death Extracts"],
        source_note="Genuine copies come from edistrict.delhigovt.nic.in.",
        official_url="https://edistrict.delhigovt.nic.in/",
        official_domain="edistrict.delhigovt.nic.in",
        match_keywords=("nct of delhi", "delhigovt", "edistrict.delhi"),
    ),
    IssuerEntry(
        id="ka_nadakacheri",
        code="KA",
        name="Karnataka Nadakacheri / Seva Sindhu (Atalji Janasnehi Kendra)",
        short_name="Karnataka · Nadakacheri",
        category="state",
        category_label="State Governments & e-District",
        documents=["Caste & Income Certificates", "Domicile & Pahani / RTC Extracts"],
        source_note="Genuine copies come from nadakacheri.karnataka.gov.in or sevasindhu.karnataka.gov.in.",
        official_url="https://nadakacheri.karnataka.gov.in/",
        official_domain="nadakacheri.karnataka.gov.in",
        match_keywords=("karnataka", "nadakacheri", "seva sindhu"),
    ),
    IssuerEntry(
        id="kl_edistrict",
        code="KL",
        name="Kerala e-District (Kerala State IT Mission)",
        short_name="Kerala e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Nativity, Community & Possession Certificates", "Non-Creamy Layer Certificates"],
        source_note="Genuine copies come from edistrict.kerala.gov.in.",
        official_url="https://edistrict.kerala.gov.in/",
        official_domain="edistrict.kerala.gov.in",
        match_keywords=("kerala", "edistrict.kerala", "ksitm"),
    ),
    IssuerEntry(
        id="hr_saral",
        code="HR",
        name="Haryana Antyodaya-SARAL Portal",
        short_name="Haryana · SARAL",
        category="state",
        category_label="State Governments & e-District",
        documents=["Haryana Residence / Domicile", "Caste & Income Certificates"],
        source_note="Genuine copies come from saralharyana.gov.in.",
        official_url="https://saralharyana.gov.in/",
        official_domain="saralharyana.gov.in",
        match_keywords=("haryana", "saralharyana"),
    ),
    IssuerEntry(
        id="pb_esewa",
        code="PB",
        name="Punjab e-Sewa / Sewa Kendra",
        short_name="Punjab · e-Sewa",
        category="state",
        category_label="State Governments & e-District",
        documents=["Residence, SC/BC Caste & Income Certificates"],
        source_note="Genuine copies come from esewa.punjab.gov.in.",
        official_url="https://esewa.punjab.gov.in/",
        official_domain="esewa.punjab.gov.in",
        match_keywords=("punjab", "esewa.punjab", "sewa kendra"),
    ),
    IssuerEntry(
        id="od_edistrict",
        code="OD",
        name="Odisha e-District",
        short_name="Odisha e-District",
        category="state",
        category_label="State Governments & e-District",
        documents=["Resident, Caste, Income & Legal Heir Certificates"],
        source_note="Genuine copies come from edistrict.odisha.gov.in.",
        official_url="https://edistrict.odisha.gov.in/",
        official_domain="edistrict.odisha.gov.in",
        match_keywords=("odisha", "edistrict.odisha"),
    ),
    IssuerEntry(
        id="as_sewasetu",
        code="AS",
        name="Assam Sewa Setu / RTPS Assam",
        short_name="Assam · Sewa Setu",
        category="state",
        category_label="State Governments & e-District",
        documents=["Permanent Residence (PRC)", "Caste, NCL & Income Certificates"],
        source_note="Genuine copies come from sewasetu.assam.gov.in.",
        official_url="https://sewasetu.assam.gov.in/",
        official_domain="sewasetu.assam.gov.in",
        match_keywords=("assam", "sewasetu"),
    ),
    IssuerEntry(
        id="udyam_note",
        code="MSME",
        name="Ministry of MSME — Udyam Registration",
        short_name="Udyam / MSME",
        category="tax_business",
        category_label="Tax, Finance & Business",
        documents=["Udyam Registration Certificate"],
        source_note="Genuine copies come from udyamregistration.gov.in (verify via QR code on the portal).",
        official_url="https://udyamregistration.gov.in/",
        official_domain="udyamregistration.gov.in",
        cca_compliant=False,
        quirk_note="Most Udyam certificate PDFs do not embed a CCA digital signature (or are browser print-to-PDFs), so they usually show as unsigned.",
        match_keywords=("udyam", "msme"),
    ),
    IssuerEntry(
        id="non_cca_notice",
        code="NOTE",
        name="Portals Using Self-Signed or Non-CCA Certificates (e.g. certain eILP / University ERPs)",
        short_name="Non-CCA / Self-Signed Portals",
        category="central",
        category_label="Central Government & Regulators",
        documents=["Select University Grade Sheets", "Arunachal Tourist eILP"],
        source_note="Verify directly on the issuing institute or state portal's official website.",
        official_url="https://www.cca.gov.in/",
        official_domain="cca.gov.in",
        cca_compliant=False,
        quirk_note="Some genuine portals sign PDFs outside India's CCA-licensed Certifying Authorities (self-signed or foreign CA). Those fail CCA trust verification by design.",
        match_keywords=(),
    ),
]

ISSUER_BY_ID = {item.id: item for item in ISSUERS}


def match_issuer(
    signer_name: str | None = None,
    signer_org: str | None = None,
    issuer_name: str | None = None,
) -> IssuerEntry | None:
    """Best-effort match from verified certificate metadata to a curated Indian issuer."""
    haystack = " ".join(
        part.strip().lower() for part in (signer_name, signer_org, issuer_name) if part
    )
    if not haystack:
        return None
    for entry in ISSUERS:
        if any(kw in haystack for kw in entry.match_keywords):
            return entry
    return None


class IssuerStatsStore:
    """Thread-safe anonymized aggregate counter (zero file/user data stored)."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        env_path = os.getenv("STATS_DB_PATH")
        raw_path = db_path if db_path is not None else env_path
        self._lock = threading.Lock()
        self._memory_counts: dict[str, dict[str, int]] = {}
        self._db_path: Path | None = Path(raw_path) if raw_path else None

        if self._db_path is not None:
            try:
                self._db_path.parent.mkdir(parents=True, exist_ok=True)
                with self._connect() as conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS issuer_stats (
                            issuer_id TEXT PRIMARY KEY,
                            checked INTEGER NOT NULL DEFAULT 0,
                            passed INTEGER NOT NULL DEFAULT 0
                        )
                        """
                    )
            except Exception as exc:
                logger.warning("Stats DB %s not writable (%s); falling back to memory.", self._db_path, exc)
                self._db_path = None

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        return sqlite3.connect(str(self._db_path), timeout=5.0)

    def record(self, issuer_id: str, passed: bool) -> None:
        if issuer_id not in ISSUER_BY_ID:
            return
        with self._lock:
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        conn.execute(
                            """
                            INSERT INTO issuer_stats (issuer_id, checked, passed)
                            VALUES (?, 1, ?)
                            ON CONFLICT(issuer_id) DO UPDATE SET
                                checked = checked + 1,
                                passed = passed + excluded.passed
                            """,
                            (issuer_id, 1 if passed else 0),
                        )
                    return
                except Exception as exc:
                    logger.debug("SQLite record failed, using memory: %s", exc)

            entry = self._memory_counts.setdefault(issuer_id, {"checked": 0, "passed": 0})
            entry["checked"] += 1
            if passed:
                entry["passed"] += 1

    def get_all(self) -> dict[str, dict[str, int]]:
        with self._lock:
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        rows = conn.execute(
                            "SELECT issuer_id, checked, passed FROM issuer_stats"
                        ).fetchall()
                    return {r[0]: {"checked": int(r[1]), "passed": int(r[2])} for r in rows}
                except Exception as exc:
                    logger.debug("SQLite read failed, using memory: %s", exc)

            return {k: dict(v) for k, v in self._memory_counts.items()}
