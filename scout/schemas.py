"""Pydantic models.

Two kinds live here:
* LLM-facing schemas (RequestAssessment, SearchPlan, BatchAnalysis, BriefDraft) that the
  model fills through `with_structured_output`. They are kept flat (no free-form dicts)
  so every provider's JSON-schema mode accepts them.
* The final MarketBrief, which code assembles from the LLM's BriefDraft plus numbers that
  code computed from the postings. The LLM never writes a statistic directly.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

# Countries the Adzuna API serves.
CountryCode = Literal[
    "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "gb",
    "in", "it", "mx", "nl", "nz", "pl", "sg", "us", "za",
]
SUPPORTED_COUNTRIES = {
    "at": "Austria", "au": "Australia", "be": "Belgium", "br": "Brazil", "ca": "Canada",
    "ch": "Switzerland", "de": "Germany", "es": "Spain", "fr": "France", "gb": "United Kingdom",
    "in": "India", "it": "Italy", "mx": "Mexico", "nl": "Netherlands", "nz": "New Zealand",
    "pl": "Poland", "sg": "Singapore", "us": "United States", "za": "South Africa",
}

Seniority = Literal["intern", "junior", "mid", "senior", "lead", "any"]
WorkMode = Literal["remote", "hybrid", "onsite", "any"]
Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]


# ---------------------------------------------------------------- intake / clarify
class RequestAssessment(BaseModel):
    """The intake node's reading of the hiring request."""

    role: str = Field(description="Best normalised job title, e.g. 'Software Engineer'. Empty if unknown.")
    location: str = Field(description="Location as it should be searched, e.g. 'Bangalore' or 'Austin, Texas'. Empty if unknown.")
    location_scope: Literal["city", "region", "country", "unknown"] = Field(
        description="city = one metro area; region = state/province; country = whole country.")
    country_code: Optional[CountryCode] = Field(
        default=None, description="Adzuna country code; null if the location is outside supported countries or unknown.")
    seniority: Seniority = "any"
    work_mode: WorkMode = "any"
    currency: Optional[str] = Field(default=None, description="ISO currency the user explicitly asked for, else null.")
    is_clear: bool = Field(description="True only if role family AND search location are unambiguous enough to search.")
    ambiguities: list[str] = Field(default_factory=list, description="What is unclear, one short line each.")
    questions: list[str] = Field(
        default_factory=list, max_length=3,
        description="1-3 targeted questions for the user, each offering concrete options. Empty when is_clear.")
    assumptions: list[str] = Field(default_factory=list, description="Defaults or guesses you made.")
    role_known: bool = Field(
        default=True, description="False if neither the request nor any answer names or hints at a real job.")
    location_known: bool = Field(
        default=True, description="False if neither the request nor any answer names or hints at a place.")


# ---------------------------------------------------------------- planning
class SearchPlan(BaseModel):
    title_variants: list[str] = Field(
        min_length=1, max_length=5,
        description="2-4 job titles employers actually use for this same role family; first is the main one.")
    location: Optional[str] = Field(description="Adzuna 'where' value (city or state). null = whole country.")
    country_code: CountryCode
    max_days_old: int = Field(default=30, ge=1, le=365, description="Only postings newer than this many days.")
    target_postings: int = Field(default=150, ge=20, le=500, description="How many postings to try to collect.")
    min_relevant_postings: int = Field(
        default=25, ge=5, le=200,
        description="Below this many relevant postings the search is broadened. Lower it (10-15) for niche roles.")
    role_definition: str = Field(
        description="One sentence: what this job actually does day to day. The classifier judges every posting against it.")
    counts_as: list[str] = Field(
        min_length=1, max_length=8,
        description="Example titles that ARE this role (synonyms, seniority variants), e.g. 'Senior Data Analyst'.")
    does_not_count: list[str] = Field(
        default_factory=list, max_length=8,
        description="Adjacent roles that look similar but are NOT this role, e.g. 'Business Analyst', 'Data Engineer'.")
    rationale: str = Field(description="One or two sentences on why this plan.")


# ---------------------------------------------------------------- batch analysis
Match = Literal["exact", "synonym", "adjacent", "different"]
PayPeriod = Literal["hour", "day", "week", "month", "year", "none"]


class PostingSignals(BaseModel):
    """The model's reading of ONE posting. Field order matters: the reason is written first,
    so the label follows from it (a cheap form of chain-of-thought)."""

    id: str = Field(description="The posting id exactly as given.")
    duties: str = Field(description="Max 12 words: the job's own duties from the snippet, or 'none stated' if the "
                                    "snippet only describes the company or benefits.")
    match_reason: str = Field(description="Max 15 words: what the job does, compared with the role definition.")
    match: Match = Field(description="exact = the target role; synonym = same work under another title; "
                                     "adjacent = related but different role; different = unrelated.")
    skills: list[str] = Field(
        default_factory=list, max_length=12,
        description="Hard skills, tools and methods the posting asks for, as written. Empty if none are named.")
    seniority: Seniority = "any"
    work_mode: WorkMode = "any"
    stated_pay_min: Optional[float] = Field(default=None, description="Lowest pay figure written in the text, as a plain number (12 LPA -> 1200000).")
    stated_pay_max: Optional[float] = Field(default=None, description="Highest pay figure written in the text, as a plain number.")
    stated_pay_period: PayPeriod = Field(default="none", description="Period of the stated pay; none if the text states no pay.")


class BatchAnalysis(BaseModel):
    postings: list[PostingSignals]


# ---------------------------------------------------------------- skill taxonomy
class SkillGroup(BaseModel):
    canonical: str = Field(description="The standard name, e.g. 'PostgreSQL', 'Power BI', 'Excel'.")
    variants: list[str] = Field(description="Every input spelling that means this skill, copied exactly.")
    specific: bool = Field(description="True for a concrete skill, tool or method a candidate can list (SQL, Power BI, "
                                       "A/B testing). False for vague areas or the job itself ('AI', 'Data Analytics', "
                                       "'Analytics', 'IT').")


class SkillTaxonomy(BaseModel):
    groups: list[SkillGroup]


# ---------------------------------------------------------------- brief
class Insight(BaseModel):
    dimension: Literal["demand", "compensation", "skills", "employers", "other"]
    finding: str = Field(description="One specific sentence. Every number must come from the provided stats.")
    confidence: Confidence
    postings_behind_it: int = Field(ge=0, description="How many postings this finding is based on.")
    evidence_posting_ids: list[str] = Field(default_factory=list, max_length=5,
                                            description="Up to 5 posting ids that illustrate the finding.")


class HiringOutlook(BaseModel):
    rating: Outlook
    reason: str = Field(description="One line, citing the signal that drove the rating.")


class BriefDraft(BaseModel):
    """What the LLM writes. Code adds the numbers and run notes."""

    summary: str = Field(description="2-3 sentences on the market for this role and location.")
    insights: list[Insight] = Field(min_length=3, max_length=8)
    suggested_job_title: str
    lead_skills: list[str] = Field(min_length=3, max_length=8,
                                   description="Skills to lead the job description with, from the top skills list.")
    salary_band_comment: str = Field(description="One line on how to use the salary band (or why there is none).")
    hiring_outlook: HiringOutlook


class SalaryBand(BaseModel):
    currency: str
    period: Literal["year"] = "year"
    low: float
    high: float
    basis: str


class Recommendations(BaseModel):
    suggested_job_title: str
    salary_band: Optional[SalaryBand]
    salary_band_comment: str
    lead_skills: list[str]


class QA(BaseModel):
    question: str
    answer: str


class RunNotes(BaseModel):
    clarifications: list[QA]
    search_plan: dict
    search_rounds: int
    tool_calls: int
    postings_fetched: int
    postings_analysed: int
    relevant_postings: int
    assumptions: list[str]
    warnings: list[str]
    llm_model: str


class MarketBrief(BaseModel):
    role: str
    location: str
    generated_at: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    market_stats: dict
    run_notes: RunNotes
