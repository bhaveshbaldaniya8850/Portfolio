"""What the twin knows about Bhavesh. Edit this file to teach it something new.

Every note is written in the first person and can stand alone as an answer: if the
language model is unavailable, the best matching note is shown word for word.

id     short name the model cites, as [[id]]
title  shown to the visitor when the note is recalled
text   the facts. Only put things here that may be public.
words  extra search words a visitor might use
proof  where the page shows it: (CSS selector, text inside that element)
ask    a follow-up question to suggest, which this note answers
"""

CORE = (
    "I'm Bhavesh Baldaniya, a GenAI engineer in Mumbai. I build production LLM systems: RAG, "
    "multi-agent workflows and MCP integrations, mostly in Python. I have worked at Logixal Cloud "
    "Solutions since February 2024, and I like taking things from client proof of concept to production."
)

NOTES = [
    dict(id="intro", title="Who I am", text=CORE,
         words="who are you about yourself introduce background summary bio bhavesh hello hi hey tell me",
         proof=("#about .about-text p", "Mumbai"), ask="Give me a short introduction"),
    dict(id="ownership", title="Proof of concept to production, alone",
         text="At Logixal I was the only engineer on an AI product from proof of concept, through the first "
              "version, to production. I owned the architecture, development, testing, deployment and "
              "monitoring. After that I informally led a team of 4 to 6 engineers, mentoring them on agent "
              "design and code quality.",
         words="lead leadership team manage mentor owner end to end sole startup logixal experience job work senior hire why",
         proof=("#experience .exp-card", "Logixal"), ask="What have you owned end to end?"),
    dict(id="clients", title="Demos in front of clients",
         text="I present demos and proofs of concept directly to clients, and I have worked with more than 10 "
              "cross-functional teams across product deployments.",
         words="client customer stakeholder communication presentation forward deployed consulting demo soft skills",
         proof=("#experience .exp-card", "Logixal"), ask="How do you work with clients?"),
    dict(id="rag", title="Multimodal RAG over 30,000 products",
         text="I built a production multimodal RAG system with GPT-4o, ElevenLabs voice and FAISS. Shoppers talk "
              "to it to find products across a catalogue of more than 30,000 items, and retrieval takes under a "
              "second.",
         words="rag retrieval augmented generation voice multimodal search catalogue sku ecommerce product discovery llm built",
         proof=("#experience .exp-bullets li", "multimodal RAG"), ask="What is the RAG system you built?"),
    dict(id="hybrid", title="Better multilingual search",
         text="I improved retrieval accuracy in several languages by combining dense embeddings, metadata "
              "filtering and hybrid BM25 re-ranking. Dense vectors catch meaning, keywords catch exact names, "
              "and the re-ranker settles the argument.",
         words="hybrid bm25 rerank re-ranking embeddings accuracy multilingual vector quality precision relevance rag",
         proof=("#experience .exp-bullets li", "metadata filtering"), ask="How do you make retrieval more accurate?"),
    dict(id="agents", title="Agents that cut support volume by 70%",
         text="I designed LangGraph multi-agent workflows for recommendations, inventory sync and checkout. "
              "They cut human support volume by 70%.",
         words="agent agents multi-agent langgraph orchestration workflow automation support impact result proud",
         proof=("#experience .exp-bullets li", "LangGraph"), ask="How did agents cut support volume by 70%?"),
    dict(id="speed", title="45 minutes down to 30 seconds",
         text="I built a recommendation service with FastAPI and FAISS that handles more than 1,000 requests a "
              "minute, and cut product sync from 45 minutes to 30 seconds. That is 90 times faster, and it "
              "lowered compute cost too.",
         words="performance hard difficult fast scale speed latency throughput optimise optimize recommendation engine sync cost impact proud achievement hardest",
         proof=("#experience .exp-bullets li", "45 minutes"), ask="How did you make a sync 90 times faster?"),
    dict(id="mcp", title="MCP servers for many tenants",
         text="I built Model Context Protocol servers that give language models one standard way to call tools "
              "across internal microservices and partner SaaS APIs, in a multi-tenant environment.",
         words="mcp model context protocol tool calling function integration saas api multi-tenant connect",
         proof=("#experience .exp-bullets li", "Model Context Protocol"), ask="What have you built with MCP?"),
    dict(id="evals", title="Watching for hallucinations",
         text="I instrument LLM workflows with Langfuse: tracing, token and cost attribution, and hallucination "
              "evaluation. It makes the system more reliable and shows where the money goes. The little trace "
              "under each of my answers here is the same idea.",
         words="langfuse langsmith observability monitoring evaluation eval hallucination trace tokens cost quality testing reliability",
         proof=("#experience .exp-bullets li", "Langfuse"), ask="How do you catch hallucinations?"),
    dict(id="interfaces", title="Interfaces for non-engineers",
         text="I shipped React chat interfaces and Streamlit dashboards that gave non-technical stakeholders "
              "direct access to AI workflows.",
         words="frontend react streamlit dashboard ui interface next.js typescript full stack",
         proof=("#skills .skill-card", "Backend"), ask="Do you do frontend work?"),
    dict(id="stack", title="My everyday tools",
         text="Python first, with FastAPI, async services, Celery, Django and WebSockets. For AI: LangGraph, "
              "LangChain, LlamaIndex, OpenAI, Gemini, Claude and Hugging Face. For search: FAISS, Pinecone, "
              "ChromaDB and Elasticsearch. For data and cloud: PostgreSQL, MongoDB, Redis, Supabase, Docker, "
              "AWS and GitHub Actions. On the front end: React, Next.js, TypeScript and Streamlit.",
         words="skills stack technology tools languages python fastapi database cloud aws docker framework know tech",
         proof=("#skills .skills-grid", ""), ask="What is in your tech stack?"),
    dict(id="shopping", title="Shopping by conversation",
         text="One of my projects is a shopping agent. You browse, filter and buy products in plain language, "
              "and the model does it by calling tools over structured APIs. It uses Python, MCP, OpenAI, "
              "FastAPI and Streamlit.",
         words="project projects shopping commerce conversational buy portfolio built",
         proof=("#projects .project-card", "Conversational Shopping"), ask="Tell me about your shopping agent"),
    dict(id="projects", title="My projects at a glance",
         text="My projects include PersonaVerseAI, a platform where AI personas debate, judge pitches and mentor; "
              "the PRIDE Mobility chatbot, my main project at Logixal; a shopping agent you talk to; a document assistant that cites its sources; hand-sign computer "
              "control; an autonomous road robot; and a book barter site.",
         words="project projects portfolio made built all list overview best work show",
         proof=("#projects .section-head", ""), ask="Which projects have you made?"),
    dict(id="personaverse", title="PersonaVerseAI, my multi-agent platform",
         text="PersonaVerseAI is my personal project: a platform where up to 5 AI personas run at once. They hold "
              "boardroom debates, hear startup pitches as venture capitalists and score the chance of investment, "
              "or mentor you one to one. I designed four layers of defence against prompt injection: input "
              "sanitisation, a risk-scoring classifier, prompt isolation and output validation. It is built with "
              "Next.js, TypeScript, Supabase, Gemini 2.5, GPT-4o and Redis. Try it at beta.personaverseai.com.",
         words="project projects personaverse personaverseai persona verse personas simulation debate boardroom vc pitch "
               "investor mentor startup founder side product multi-agent agents security injection guardrail defence defense next.js",
         proof=("#projects .project-card", "Persona"), ask="What is PersonaVerseAI?"),
    dict(id="pride", title="PRIDE Mobility, my main project at Logixal",
         text="My main project at Logixal is a generative AI chatbot for Pride Mobility's dealer portal. "
              "Distributors discover products, get recommendations and place orders in conversation, backed by "
              "services connected to the enterprise catalogue and ordering systems. I used LLMs, Python, FastAPI "
              "and REST APIs. The portal is at pridemobility365.com, but the chatbot is only there for signed-in "
              "dealers. For its results, ask the real me.",
         words="project projects pride mobility pridemobility365 dealer distributor portal b2b chatbot order ordering "
               "logixal biggest major main contribution client enterprise catalog",
         proof=("#projects .project-card", "PRIDE"), ask="What did you build for PRIDE Mobility?"),
    dict(id="docs", title="A document assistant that cites its sources",
         text="I built a multi-document RAG assistant that gives source citations and re-ranks individual "
              "chunks. It can be used on legal, HR, healthcare and enterprise knowledge bases, and is made with "
              "LlamaIndex, ChromaDB, FastAPI and React.",
         words="project projects document knowledge assistant citations legal hr healthcare pdf llamaindex chromadb",
         proof=("#projects .project-card", "Knowledge Assistant"), ask="Have you built a document assistant?"),
    dict(id="gesture", title="Controlling a computer by hand signs",
         text="I made a real-time computer vision app with OpenCV and MediaPipe. It recognises hand gestures and "
              "sign language and turns them into system commands and screen controls.",
         words="project projects computer vision gesture sign language opencv mediapipe camera accessibility fun unusual",
         proof=("#projects .project-card", "Gesture"), ask="What is your computer vision project?"),
    dict(id="robot", title="A robot ranked 18th in India",
         text="I build robots too. My autonomous road robot, on a Raspberry Pi with "
              "path planning and computer vision, ranked 18th nationwide in IIT Bombay's e-Yantra competition. "
              "I also came 24th in the International Rover Design Challenge and won a line-following robot "
              "contest.",
         words="robot robotics eyantra e-yantra iit bombay rover raspberry pi competition award achievement hardware rank surprise fun fact interesting",
         proof=("#projects .project-card", "Road Bot"), ask="Tell me about the robots"),
    dict(id="barter", title="Trading books instead of buying them",
         text="Knowledge²+1 is a book barter platform I built with Django. People list, trade or gift books, and "
              "there is an e-library alongside. The code is public on my GitHub.",
         words="project projects book barter django library knowledge open source code github",
         proof=("#projects .project-card", "Barter"), ask="What is the book barter project?"),
    dict(id="education", title="MCA at NMIMS",
         text="I hold an MCA from NMIMS, Mukesh Patel School of Technology in Mumbai, finished in 2024 with a GPA "
              "of 3.42 out of 4. Before that I did a B.Sc. in Computer Science at the University of Mumbai, "
              "finished in 2022 with 8.33 out of 10. I also hold AWS Cloud Technical Essentials.",
         words="education degree university college mca bsc study gpa certificate certification aws qualification school",
         proof=("#about .timeline-item", "NMIMS"), ask="Where did you study?"),
    dict(id="community", title="Outside work",
         text="I chaired Team RAYS, where we organised more than 25 online webinars, and I spent two years on "
              "community service in an Adivasi village.",
         words="volunteer community hobbies outside work personal life person culture values chairperson webinar rays adivasi village",
         proof=("#achievements .ach-card", "Adivasi"), ask="What do you do outside work?"),
    dict(id="contact", title="Reaching the real me",
         text="For roles, projects, pay, dates or anything that needs a decision, talk to the human: "
              "bhaveshbaldaniya8850@gmail.com, or ask me here to open a call request or a message form. I'm open to hearing about GenAI "
              "engineering roles, and I take on consulting and freelance AI projects.",
         words="contact email hire hiring available availability role job opportunity freelance consulting salary pay ctc rate notice period "
               "relocate remote visa interview call meeting schedule start join phone reach talk offer",
         proof=("#contact .contact-links", ""), ask="How do I reach the real Bhavesh?"),
    dict(id="twin", title="How this twin works",
         text="I'm an AI, not the human. Your question passes a guard, a small BM25 search written in Python picks "
              "the notes that matter, and Google's Gemini answers from those notes only. The numbers "
              "under each answer are real. If I don't have a note on something, I say so.",
         words="how do you work twin bot chatbot ai real human are you prompt instructions system built this made model jailbreak hack secret",
         proof=("#hero .hero-visual", ""), ask="How do you work, twin?"),
]

BY_ID = {n["id"]: n for n in NOTES}

# Used to compare a pasted job description with the record without a language model.
SKILLS = [
    "Python", "FastAPI", "Django", "Celery", "WebSockets", "Microservices", "LangGraph", "LangChain",
    "LlamaIndex", "OpenAI", "Gemini", "Claude", "Hugging Face", "RAG", "MCP", "FAISS", "Pinecone",
    "ChromaDB", "Elasticsearch", "PostgreSQL", "MongoDB", "Redis", "Supabase", "Docker", "AWS", "CI/CD",
    "GitHub Actions", "React", "Next.js", "TypeScript", "Streamlit", "Langfuse", "LangSmith", "OpenCV",
    "Prompt engineering", "Embeddings", "SQL",
]
