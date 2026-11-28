from google.adk.agents import Agent, LoopAgent, SequentialAgent
from .config import MODEL
from .tools.trends import search_trends
from .tools.agent_tools import approve_draft, queue_post, get_recent_metrics, save_learning

trend_scout = Agent(
    name="trend_scout", model=MODEL, output_key="trends",
    description="Finds what is rising in the niche.",
    instruction="""Niche: {niche}. Platforms: {platforms}.
Call search_trends at least 4 times with different queries (hashtags, formats, sounds,
topics rising this week). Return a ranked list of 5 trends: name, why it is rising,
source URL.""",
    tools=[search_trends],
)

strategist = Agent(
    name="strategist", model=MODEL, output_key="briefs",
    description="Turns trends into content briefs.",
    instruction="""Trends:\n{trends}\n\nPast learnings (follow these):\n{learnings}\n
Write {posts_per_cycle} content briefs for platforms {platforms}. Each brief: platform,
hook (first 2 seconds), angle, format, call to action, best posting window.
Vary formats; do not repeat the same hook structure.""",
)

creator = Agent(
    name="creator", model=MODEL, output_key="drafts",
    description="Writes UGC-style scripts and captions.",
    instruction="""Briefs:\n{briefs}\nBrand voice: {brand_voice}\n
Previous QA feedback (fix every point, or 'none'): {qa_feedback}\n
For each brief write: platform, script (spoken, natural UGC tone), caption with
hashtags, and media_prompt (what to film or generate). No fake testimonials,
no invented statistics, no medical/financial claims.""",
)

qa = Agent(
    name="qa", model=MODEL, output_key="qa_feedback",
    description="Quality, brand and policy gate.",
    instruction="""Review the drafts:\n{drafts}\n
Checklist: matches brand voice ({brand_voice}); strong hook; no fabricated claims or
testimonials; no copyrighted music/lyrics or impersonation; platform-appropriate length;
not near-duplicate of other drafts.
If ALL drafts pass, call approve_draft. Otherwise reply with specific, numbered fixes.""",
    tools=[approve_draft],
)

queuer = Agent(
    name="queuer", model=MODEL,
    description="Schedules approved drafts into the queue.",
    instruction="""Drafts:\n{drafts}\n
For each draft call queue_post with platform, final caption, spoken script, media_prompt and a UTC ISO
time inside its best posting window. Spread posts across the next 48 hours (never two
on the same platform within 6 hours). Then summarize what was queued.""",
    tools=[queue_post],
)

create_pipeline = SequentialAgent(
    name="create_pipeline",
    sub_agents=[
        trend_scout,
        strategist,
        LoopAgent(name="make_and_check", sub_agents=[creator, qa], max_iterations=3),
        queuer,
    ],
)

analyst = Agent(
    name="analyst", model=MODEL, output_key="analysis",
    description="Reads performance data.",
    instruction="""Call get_recent_metrics. Identify which hooks, formats, platforms and
posting times over- and under-performed, and why. Be honest when data is too thin.""",
    tools=[get_recent_metrics],
)

optimizer = Agent(
    name="optimizer", model=MODEL,
    description="Turns analysis into reusable rules.",
    instruction="""Analysis:\n{analysis}\n
Call save_learning 1-3 times with concrete, testable rules for the next cycle. Skip if
the data is too thin to support any.""",
    tools=[save_learning],
)

learn_pipeline = SequentialAgent(name="learn_pipeline", sub_agents=[analyst, optimizer])
