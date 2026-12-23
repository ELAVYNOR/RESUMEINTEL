from fastapi import APIRouter

from backend.ai.analyzer import analyze_job_description, provider_status
from backend.ai.matcher import match_skills
from backend.ai.schemas import (
    JobDescriptionRequest,
    JobDescriptionResponse,
    SkillMatchRequest,
    SkillMatchResponse,
    SkillPreviewResponse,
)
from backend.ai.schemas import (
    ProjectRankingRequest,
    ProjectRankingResponse,
    SummaryRequest,
    SummaryResponse,
    ProjectRewriteRequest,
    ProjectRewriteResponse,
    ATSScoreRequest,
    ATSScoreResponse,
    OptimizedResumeRequest,
    OptimizedResumeResponse,
)
from backend.ai.project_ranker import rank_projects
from backend.ai.summary_generator import generate_summary
from backend.ai.project_rewriter import rewrite_projects
from backend.ai.ats_score import calculate_ats_score
from backend.ai.resume_optimizer import optimize_resume

router = APIRouter(
    prefix="/ai",
    tags=["AI"]
)


@router.get("/providers")
def get_providers():
    """Return provider availability without exposing API keys."""
    return provider_status()


# Unexpected errors are logged centrally and returned as generic responses.
@router.post("/job-description/analyze", response_model=JobDescriptionResponse)
def analyze_job(request: JobDescriptionRequest):
    return JobDescriptionResponse(**analyze_job_description(request.job_description))


@router.post("/skill-match", response_model=SkillMatchResponse)
def skill_match(request: SkillMatchRequest):
    return SkillMatchResponse(**match_skills(request.job_skills))


@router.post("/project-rank", response_model=ProjectRankingResponse)
def project_rank(request: ProjectRankingRequest):
    return ProjectRankingResponse(**rank_projects(request.job_description))


@router.post("/generate-summary", response_model=SummaryResponse)
def generate_ai_summary(request: SummaryRequest):
    ranking = rank_projects(request.job_description)
    summary = generate_summary(
        request.job_description, ranking["top_projects"]
    )
    return SummaryResponse(summary=summary)


@router.post("/rewrite-projects", response_model=ProjectRewriteResponse)
def rewrite_ai_projects(request: ProjectRewriteRequest):
    ranking = rank_projects(request.job_description)
    projects = rewrite_projects(
        request.job_description, ranking["top_projects"]
    )
    return ProjectRewriteResponse(projects=projects)


@router.post("/ats-score", response_model=ATSScoreResponse)
def ats_score(request: ATSScoreRequest):
    analysis = analyze_job_description(request.job_description)
    skills = match_skills(analysis)
    ranking = rank_projects(request.job_description)
    return ATSScoreResponse(**calculate_ats_score(skills, ranking))


@router.post("/skill-preview", response_model=SkillPreviewResponse)
def preview_resume_skills(request: JobDescriptionRequest):
    analysis = analyze_job_description(request.job_description)
    return SkillPreviewResponse(
        analysis=analysis,
        skill_match=match_skills(analysis),
    )


@router.post("/optimize-resume", response_model=OptimizedResumeResponse)
def optimize_ai_resume(request: OptimizedResumeRequest):
    return OptimizedResumeResponse(**optimize_resume(request.job_description))
