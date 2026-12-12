# Graph Report - AI PROJECT  (2026-12-13)

## Corpus Check
- 132 files · ~103,575 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 4 file(s) not represented in the graph (top: (none) 3, .example 1)

## Summary
- 1901 nodes · 4524 edges · 94 communities (75 shown, 19 thin omitted)
- Extraction: 91% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 384 edges (avg confidence: 0.9)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Dataset Manifest & Splits
- Framework-Free Agent Loop
- LangSmith Dataset Builder
- OpenEvals LLM Judges
- RAG Evaluators & Guardrails
- OpenRouter LLM & Settings
- SQLite Dev Response Cache
- Course Labs & Prompt Book
- Deterministic Eval Checks
- Per-Agent Tool Allowlists
- Input & External Guardrails
- Web Tool Test Suite
- Proposal Architecture & Agents
- Pydantic Output Contracts
- Content Validation & Pillow
- Fake LLM & Usage Telemetry
- Approval-Gated Publisher
- ToolNode Test Harness
- Unicode Text Validators
- SSRF-Safe Web & Tavily
- Tool Output Self-Checks
- Agent Factory & Middleware
- Platform Profile Contracts
- Output Guard & Checkers
- CheckResult & Assertions
- MCP Client Adapter Bridge
- Agents Offline Safety Demo
- Multi-Server MCP Config
- Agent Loop Tests
- Project Rules & Working Guide
- Instagram & LinkedIn Renders
- Memory Store & Checkpoints
- Fail-Closed Eval Gate Demo
- Runtime Context & Memory Tools
- OpenRouter Model Catalog
- Read-Only Metrics SQLite DB
- MCP Agent Access Allowlists
- Reusable Gate Retry Subgraph
- Tool Output Verification
- Eval & Smoke CLI Scripts
- LLM Configuration Tests
- Checkpoint Resume & HITL Tests
- Instagram v1 Profile Config
- LinkedIn v1 Profile Config
- Scoped Memory Store CRUD
- FastMCP Server Integration Tests
- JSONL Token Usage Telemetry
- Metadata-Only MCP Audit Log
- FastMCP Stdio Server
- JudgeResult Schema Validation
- LangSmith Upload Dry-Run Tests
- Memory Safety & UI Helpers
- SQLite Async Checkpointers
- Memory Vector Embeddings
- Run Gate Core Execution
- Fixture Self-Test Candidates
- Memory Record Serialization
- Frozen Eval Fixtures Loader
- MCP Payload Schema Validation
- Project Path Resolution
- GateState & Policy Models
- Gate Constraint Aggregators
- MCP Offline Integration Demo
- Factory & Contract Tests
- Scripted Failure Test Models
- CampaignState & Reducers
- Free Model Catalog CLI
- Thread ID & Postgres Checkpoints
- External Content Neutralizer
- Tool Crash Message Handling
- Dynamic Memory Prompt Builder
- Offline Pytest Fixtures
- User Namespace Isolation
- Durable SQLite Saver Setup
- HTML Text Extractor
- MCP Architecture Notes
- Deterministic Hash Embeddings
- Startup & Smoke Offline Tests
- Agent Harness & Loop Notes
- Instagram v1 Fixture Asset
- LinkedIn v1 Fixture Asset
- Lab 1 & Observability Mapping
- Lab 6 & Streaming Mapping
- Lethal Trifecta Enforcement
- Lab 2 & Model Layer Mapping
- Lab 3 & StateGraph Mapping
- Lab 4 & Tool Suite Mapping
- Project Packaging Config

## God Nodes (most connected - your core abstractions)
1. `CheckResult` - 64 edges
2. `load_profile()` - 37 edges
3. `env_str()` - 34 edges
4. `MCPAdapter` - 31 edges
5. `ToolError` - 31 edges
6. `MemoryStore` - 30 edges
7. `fail()` - 25 edges
8. `publish_or_simulate()` - 25 edges
9. `run_gate()` - 23 edges
10. `ScriptedToolModel` - 23 edges

## Surprising Connections (you probably didn't know these)
- `build()` --calls--> `build_agent()`  [INFERRED]
  labs/agents_demo.py → src/contentos/agents/factory.py
- `main()` --calls--> `build_agent()`  [INFERRED]
  labs/agents_demo.py → src/contentos/agents/factory.py
- `main()` --calls--> `build_gate_subgraph()`  [INFERRED]
  labs/agents_demo.py → src/contentos/agents/gate_graph.py
- `main()` --calls--> `policy_table()`  [INFERRED]
  labs/agents_demo.py → src/contentos/agents/policy.py
- `main()` --uses--> `Rubric`  [INFERRED]
  labs/agents_demo.py → src/contentos/evals/gate.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Dark Navy and Gold Repeatable Workflow Renders** — data_renders_instagram_a_repeatable_workflow_55f78f1d16b2_graphic, data_renders_instagram_a_repeatable_workflow_c3d39ea9dec0_graphic, data_renders_linkedin_a_repeatable_workflow_1342f3028a8d_graphic, data_renders_linkedin_a_repeatable_workflow_87bbd512ba5d_graphic, data_renders_linkedin_a_repeatable_workflow_c6aa7e775c7b_graphic [EXTRACTED 1.00]
- **Write it down once. Cross-Platform Variants** — data_renders_instagram_a_repeatable_workflow_a1d1a56a7514_graphic, data_renders_instagram_a_repeatable_workflow_c3d39ea9dec0_graphic, data_renders_linkedin_a_repeatable_workflow_c6aa7e775c7b_graphic [EXTRACTED 1.00]

## Communities (94 total, 19 thin omitted)

### Community 0 - "Dataset Manifest & Splits"
Cohesion: 0.05
Nodes (64): dev, held_out, instagram, linkedin, total, types, dev, held_out (+56 more)

### Community 1 - "Framework-Free Agent Loop"
Cohesion: 0.07
Nodes (29): AgentResult, _assistant_history_message(), _build_tools(), count_words(), demo_max_steps(), _demo_ok(), demo_tool_call(), demo_tool_error() (+21 more)

### Community 2 - "LangSmith Dataset Builder"
Cohesion: 0.07
Nodes (36): main(), _as_example_create(), _client(), main(), upload_one(), verify_one(), _adapter_fixtures(), _agent_examples() (+28 more)

### Community 3 - "OpenEvals LLM Judges"
Cohesion: 0.08
Nodes (29): _candidate(), _json(), _judge_model(), JudgeError, live_judge_available(), make_agent_judge(), build_prompt(), judge() (+21 more)

### Community 4 - "RAG Evaluators & Guardrails"
Cohesion: 0.08
Nodes (34): _check(), build_rag_judges(), evaluate_rag(), load_rag_cases(), rag_evaluator(), evaluate(), rag_evaluators(), RagCase (+26 more)

### Community 5 - "OpenRouter LLM & Settings"
Cohesion: 0.08
Nodes (17): _build_parser(), _cache_for_path(), ConfigurationError, _configure_tracing(), configured_models(), get_dev_cache(), get_model(), get_rate_limiter() (+9 more)

### Community 6 - "SQLite Dev Response Cache"
Cohesion: 0.10
Nodes (12): _decode_generation(), _encode_generation(), SQLiteCache, make_generation(), test_cache_survives_a_new_instance(), test_clear_removes_entries(), test_corrupt_entry_is_a_miss_not_a_crash(), test_langchain_uses_the_cache_for_a_repeated_call() (+4 more)

### Community 7 - "Course Labs & Prompt Book"
Cohesion: 0.05
Nodes (43): Agentic AI Course Lab Slides (Labs 1-4, 6-10), Five Multi-Agent Patterns, Lab 10: Context Engineering, Multi-Agent Patterns, Guardrails & Evals, Lab 7: Model Context Protocol (MCP) & MCPAdapter, Lab 8: Middleware, LangSmith, HITL, Store & RAG Intro, Lab 9: Loaders, CRAG, Self-RAG, Agentic RAG & Deep Agents, The Lethal Trifecta (Simon Willison, 2025), METR Task-Length Doubling (2025) (+35 more)

### Community 8 - "Deterministic Eval Checks"
Cohesion: 0.15
Nodes (39): analytics_check(), analytics_evaluator(), evaluate(), approval_check(), approval_evaluator(), evaluate(), constraints_checks(), constraints_evaluator() (+31 more)

### Community 9 - "Per-Agent Tool Allowlists"
Cohesion: 0.09
Nodes (15): AllowlistError, assert_subset(), tool_names_for_agent(), tools_for_agent(), calculate_rate(), judge_quality(), render_template(), validate_caption() (+7 more)

### Community 10 - "Input & External Guardrails"
Cohesion: 0.10
Nodes (16): AgentGuardrailError, _context_value(), external_content_guard(), ExternalContentError, input_guard(), InputRejected, _last_human_text(), LLMOutputChecker (+8 more)

### Community 11 - "Web Tool Test Suite"
Cohesion: 0.08
Nodes (25): FakeResponse, public_resolver(), test_duplicate_search_urls_are_caught_as_a_silent_wrong_answer(), test_fetch_blocks_a_redirect_to_loopback_before_the_second_request(), get(), test_fetch_blocks_non_http_schemes_and_bare_intranet_names(), test_fetch_blocks_private_and_loopback_addresses(), get() (+17 more)

### Community 12 - "Proposal Architecture & Agents"
Cohesion: 0.07
Nodes (33): Analyst Agent, content-os-analyst-eval Dataset, ContentOps MCP Server, Creator Orchestrator, Designer Agent, content-os-designer-eval Dataset, content-os-end-to-end-eval Dataset, Approved URL Fetcher (fetch_source) (+25 more)

### Community 13 - "Pydantic Output Contracts"
Cohesion: 0.10
Nodes (22): AnalystResult, Brief, CaptionResult, Claim, Contract, DesignResult, HookCandidate, HookResult (+14 more)

### Community 14 - "Content Validation & Pillow"
Cohesion: 0.11
Nodes (19): calculate_rate_value(), _font(), _platform_or_error(), render_post(), _safe_project_path(), validate_caption_report(), validate_hook_report(), validate_image_report() (+11 more)

### Community 15 - "Fake LLM & Usage Telemetry"
Cohesion: 0.10
Nodes (13): fake_ai(), FakeChatModel, FakeModelExhausted, read_usage_log(), test_fake_ai_builds_usage_cost_and_tool_calls(), test_fake_model_can_loop_when_asked(), test_fake_model_raises_when_script_is_exhausted(), test_fake_model_returns_scripted_replies_and_records_calls() (+5 more)

### Community 16 - "Approval-Gated Publisher"
Cohesion: 0.15
Nodes (20): PublishResult, _failed(), publish_or_simulate(), _rejected(), _simulation_receipt(), approval(), payload(), test_adapter_error_is_failed_not_published() (+12 more)

### Community 17 - "ToolNode Test Harness"
Cohesion: 0.10
Nodes (13): build_tool_graph(), _guard(), ScriptedToolModel, broken_rate(), exploding_tool(), large_tool(), test_graph_build_rejects_an_empty_tool_list(), test_graph_catches_an_unexpected_crash_as_a_readable_result() (+5 more)

### Community 18 - "Unicode Text Validators"
Cohesion: 0.12
Nodes (24): calculate_rate(), emoji_count(), find_prohibited_terms(), validate_caption(), validate_hook(), word_count(), caption_result(), hook_result() (+16 more)

### Community 19 - "SSRF-Safe Web & Tavily"
Cohesion: 0.15
Nodes (13): ToolError, _blocked_address(), check_public_url(), _decode(), extract_text(), fetch_url(), _http_error(), _is_text_content_type() (+5 more)

### Community 20 - "Tool Output Self-Checks"
Cohesion: 0.12
Nodes (24): criteria_for(), judge_candidate(), check_tool_output(), caption(), hook(), judge_reply(), research(), test_both_render_themes_are_valid() (+16 more)

### Community 21 - "Agent Factory & Middleware"
Cohesion: 0.11
Nodes (11): build_agent(), _build_middleware(), _fallback_models(), _reasoning(), _tool_error_content(), policy_for(), RolePolicy, test_build_agent_refuses_a_tool_outside_the_role_allowlist() (+3 more)

### Community 22 - "Platform Profile Contracts"
Cohesion: 0.11
Nodes (10): PlatformProfile, ensure_assets(), clear_profile_cache(), get_profile(), list_profiles(), load_profile(), _profile_path(), ProfileError (+2 more)

### Community 23 - "Output Guard & Checkers"
Cohesion: 0.13
Nodes (16): static_output_checker(), email_rate(), exploding_rate(), fake_render(), looping_rate(), offline_agent(), poisoned_rate(), run() (+8 more)

### Community 24 - "CheckResult & Assertions"
Cohesion: 0.16
Nodes (21): dump_checks(), CheckResult, _fail(), failures(), _ok(), rates_match(), validate_analytics(), validate_contract() (+13 more)

### Community 25 - "MCP Client Adapter Bridge"
Cohesion: 0.14
Nodes (7): MCPAdapter, _call(), _unwrap(), test_allowlist_blocks_calls_and_records_them(), scenario(), scenario(), scenario()

### Community 26 - "Agents Offline Safety Demo"
Cohesion: 0.11
Nodes (12): BoomModel, build(), exploding_rate(), invoke(), looping_rate(), LoopModel, main(), always_bad() (+4 more)

### Community 27 - "Multi-Server MCP Config"
Cohesion: 0.14
Nodes (12): build_multi_server_config(), enabled_server_names(), load_multi_server_config(), _local_server_args(), test_adapter_requires_async_context(), test_audit_log_records_latency_category_and_schema_without_text(), scenario(), test_config_rejects_a_malformed_file() (+4 more)

### Community 28 - "Agent Loop Tests"
Cohesion: 0.10
Nodes (11): quiet(), test_a_tool_exception_becomes_an_observation(), explode(), test_count_words_is_unicode_aware(), test_each_required_demo_passes(), test_final_answer_resends_the_full_history(), test_loop_stops_at_max_steps_and_does_not_execute_pending_calls(), test_max_steps_must_be_positive() (+3 more)

### Community 29 - "Project Rules & Working Guide"
Cohesion: 0.09
Nodes (23): CONTENT OS Project Rules (agent.md), Non-Negotiable Architecture and Safety Rules, LinkedIn and Instagram Versioned Platform Profiles, Seven Agents and Pipeline Flow, CONTENT OS Technology Stack, Project Working Method, Local Project Data Directory (data/README.md), Workflow vs Agent and Bounded Autonomy (+15 more)

### Community 30 - "Instagram & LinkedIn Renders"
Cohesion: 0.09
Nodes (24): Copy: A repeatable workflow / Write the steps once., Instagram Render: A repeatable workflow (55f78f1d16b2), Instagram 4:5 Portrait Editorial Card Layout (55f78f1d16b2), Dark Navy and Gold Accent Palette (55f78f1d16b2), Copy: A repeatable workflow / Write it down once. (a1d1a56a7514), Instagram Render: A repeatable workflow (a1d1a56a7514), Instagram 4:5 Portrait Editorial Card Layout (a1d1a56a7514), Warm Cream and Terracotta Accent Palette (a1d1a56a7514) (+16 more)

### Community 31 - "Memory Store & Checkpoints"
Cohesion: 0.14
Nodes (12): memory_checkpointer(), resume_after_crash(), resume_interrupt(), state_history(), state_snapshot(), thread_config(), ThreadSnapshot, _to_view() (+4 more)

### Community 32 - "Fail-Closed Eval Gate Demo"
Cohesion: 0.15
Nodes (12): main(), show(), GateContext, RunRecord, negative_cases(), passing_judge(), rubric_for(), run_fixture_suite() (+4 more)

### Community 33 - "Runtime Context & Memory Tools"
Cohesion: 0.16
Nodes (8): AgentContext, _context_value(), _identity(), memory_tools(), recall_memories(), save_preference(), _store_for(), tools_for_memory()

### Community 34 - "OpenRouter Model Catalog"
Cohesion: 0.17
Nodes (10): _as_model(), CatalogModel, _is_zero(), select_free_models(), select_vision_models(), record(), test_malformed_records_are_ignored(), test_model_properties_and_context_sorting() (+2 more)

### Community 35 - "Read-Only Metrics SQLite DB"
Cohesion: 0.17
Nodes (8): main(), _clean_campaign_id(), _display_path(), open_read_only(), read_metrics(), resolve_db_path(), sample_metrics_rows(), seed_metrics_db()

### Community 36 - "MCP Agent Access Allowlists"
Cohesion: 0.15
Nodes (6): assert_agent_can_connect(), MCPAllowlistError, MCPConnectionError, MCPError, MCPProtocolError, resolve_server_path()

### Community 37 - "Reusable Gate Retry Subgraph"
Cohesion: 0.19
Nodes (11): build_gate_subgraph(), run_gate_node(), Rubric, exact_check(), passing_judge(), test_a_judge_error_is_also_bounded_and_ends_in_needs_review(), test_a_negative_revision_budget_is_rejected(), test_retry_receives_the_exact_feedback_and_can_pass() (+3 more)

### Community 38 - "Tool Output Verification"
Cohesion: 0.24
Nodes (14): _check_envelope(), _check_fetch(), _check_image(), _check_judge(), _check_rate(), _check_render(), _check_search(), _check_validation() (+6 more)

### Community 39 - "Eval & Smoke CLI Scripts"
Cohesion: 0.17
Nodes (8): main(), main(), _print_section(), run_offline(), run_real_call(), show_message_types(), show_multimodal_difference(), show_three_views()

### Community 40 - "LLM Configuration Tests"
Cohesion: 0.25
Nodes (15): configure(), test_cli_check_prints_roles(), test_cli_refuses_to_start_when_judge_equals_strong(), test_configured_models_reads_all_roles(), test_get_model_attaches_usage_logger(), test_get_model_builds_chat_openrouter_offline(), test_get_model_can_override_temperature_and_max_tokens(), test_get_model_uses_sqlite_cache_when_enabled() (+7 more)

### Community 41 - "Checkpoint Resume & HITL Tests"
Cohesion: 0.13
Nodes (10): _approval_graph(), wait(), AsyncDemoState, _campaign_graph(), first(), last(), DemoState, test_async_sqlite_saver_can_resume_and_delete() (+2 more)

### Community 42 - "Instagram v1 Profile Config"
Cohesion: 0.10
Nodes (19): audience, body_word_range, cta, display_name, emoji_limit, format, hashtag_range, hook_word_range (+11 more)

### Community 43 - "LinkedIn v1 Profile Config"
Cohesion: 0.10
Nodes (19): audience, body_word_range, cta, display_name, emoji_limit, format, hashtag_range, hook_word_range (+11 more)

### Community 45 - "FastMCP Server Integration Tests"
Cohesion: 0.18
Nodes (10): _adapter(), metrics_db(), test_database_write_fails_when_opened_read_only(), test_discovery_lists_exactly_three_read_only_tools(), scenario(), test_empty_campaign_and_limit_validation(), test_missing_database_is_a_typed_error(), test_read_metrics_returns_rows_and_provenance() (+2 more)

### Community 46 - "JSONL Token Usage Telemetry"
Cohesion: 0.23
Nodes (4): JsonlUsageLogger, _message_from_response(), _reported_cost(), _token_counts()

### Community 47 - "Metadata-Only MCP Audit Log"
Cohesion: 0.17
Nodes (6): append_audit(), AuditRecord, classify(), read_audit(), summarize(), test_audit_round_trip_and_summary()

### Community 48 - "FastMCP Stdio Server"
Cohesion: 0.12
Nodes (6): campaign_brief(), fetch_source(), main(), platform_profiles(), read_metrics(), search_topic()

### Community 49 - "JudgeResult Schema Validation"
Cohesion: 0.17
Nodes (5): JudgeResult, GateResult, _run_one_check(), ScriptedJudge, _validate_judge()

### Community 50 - "LangSmith Upload Dry-Run Tests"
Cohesion: 0.16
Nodes (7): draft(), FakeClient, load_script(), test_upload_refuses_to_overwrite_without_replace(), test_upload_writes_examples_with_splits(), test_verify_reads_the_counts_back(), test_verify_reports_a_missing_example()

### Community 51 - "Memory Safety & UI Helpers"
Cohesion: 0.18
Nodes (7): validate_memory_text(), delete_memory(), list_memories(), memory_rows(), render_memory_manager(), search_memories(), update_memory()

### Community 52 - "SQLite Async Checkpointers"
Cohesion: 0.16
Nodes (6): adelete_thread(), aresume_after_crash(), aresume_interrupt(), configured_checkpoint_path(), delete_thread(), _saver()

### Community 53 - "Memory Vector Embeddings"
Cohesion: 0.15
Nodes (5): embedding_dims(), get_embeddings(), _lexical_score(), sqlite_store(), _tokens()

### Community 54 - "Run Gate Core Execution"
Cohesion: 0.26
Nodes (12): run_gate(), bad_check(), good_reply(), ok_check(), rubric(), test_broken_judge_replies_fail_closed(), test_code_failure_never_reaches_the_judge(), test_good_candidate_passes() (+4 more)

### Community 55 - "Fixture Self-Test Candidates"
Cohesion: 0.29
Nodes (10): known_bad(), known_good(), _needs_review(), profile_body_max(), _prose(), _publish_payload(), _research_fixture(), _source_ids() (+2 more)

### Community 56 - "Memory Record Serialization"
Cohesion: 0.22
Nodes (3): _iso(), MemoryRecord, create_memory()

### Community 57 - "Frozen Eval Fixtures Loader"
Cohesion: 0.21
Nodes (3): FixtureError, get_fixture(), load_fixtures()

### Community 58 - "MCP Payload Schema Validation"
Cohesion: 0.27
Nodes (7): _envelope_problems(), model_from_input_schema(), _python_type(), _read_metrics_problems(), SchemaCheck, validate_tool_result(), test_schema_check_rejects_a_broken_payload()

### Community 59 - "Project Path Resolution"
Cohesion: 0.19
Nodes (6): resolve_project_path(), usage_log_path(), test_env_bool_parses_known_values(), test_env_bool_rejects_typo(), test_env_str_treats_blank_as_unset(), test_relative_paths_resolve_from_project_root()

### Community 61 - "Gate Constraint Aggregators"
Cohesion: 0.23
Nodes (9): constraints_check(), profile_for(), schema_check(), status_check(), checks_for(), constraints(), prohibited(), schema() (+1 more)

### Community 62 - "MCP Offline Integration Demo"
Cohesion: 0.38
Nodes (8): audit(), calls(), config(), discovery(), heading(), main(), permissions_and_write(), connect()

### Community 63 - "Factory & Contract Tests"
Cohesion: 0.27
Nodes (7): test_input_guard_rejects_a_pasted_credential(), test_both_v1_profiles_load_and_match_agent_limits(), test_caption_rejects_extra_fields(), test_get_profile_parses_version_and_rejects_nonsense(), test_hook_contract_requires_exactly_three_candidates(), test_judge_result_accepts_pass_alias_and_rejects_out_of_range(), test_profile_rejects_bad_range()

### Community 65 - "CampaignState & Reducers"
Cohesion: 0.20
Nodes (3): append_unique(), CampaignState, merge_retry_counts()

### Community 66 - "Free Model Catalog CLI"
Cohesion: 0.27
Nodes (4): _env_example(), fetch_catalogue(), _format_table(), main()

### Community 67 - "Thread ID & Postgres Checkpoints"
Cohesion: 0.27
Nodes (6): campaign_thread_id(), CheckpointError, postgres_checkpointer(), _slug(), test_campaign_thread_id_is_stable_and_user_scoped(), test_postgres_factory_explains_the_optional_dependency()

### Community 68 - "External Content Neutralizer"
Cohesion: 0.25
Nodes (3): ExternalContentMiddleware, _replace_instruction_text(), sanitize_tool_message()

### Community 70 - "Dynamic Memory Prompt Builder"
Cohesion: 0.36
Nodes (4): _context_value(), format_memory_block(), _last_human_text(), memory_block_for_request()

### Community 72 - "User Namespace Isolation"
Cohesion: 0.29
Nodes (3): _label_for(), MemoryErrorBase, MemoryRejected

### Community 75 - "MCP Architecture Notes"
Cohesion: 0.33
Nodes (6): MCP Architecture Notes (mcp/NOTES.md), N+M Integration via Host Catalog Aggregation, stdio vs Streamable HTTP Transport, MCP Host, Client (MCPAdapter), and Server Separation, B05 LangChain Tools, SSRF Fetch, and Allowlists, B06 Read-Only FastMCP Server and MCPAdapter

### Community 77 - "Startup & Smoke Offline Tests"
Cohesion: 0.47
Nodes (3): test_module_startup_refuses_equal_judge_in_a_fresh_process(), test_smoke_script_runs_offline(), test_smoke_script_without_key_explains_the_problem()

### Community 79 - "Agent Harness & Loop Notes"
Cohesion: 0.40
Nodes (5): Lab Notes on the Agent Loop (labs/NOTES.md), Agent Harness as Operating System, Perceive-Reason-Act-Observe Loop and MAX_STEPS, Tokens, History Resending Cost, and Context Window, B02 Framework-Free Agent Loop (labs/agent_loop.py)

### Community 80 - "Instagram v1 Fixture Asset"
Cohesion: 0.50
Nodes (4): Synthetic Blank Fixture Asset for Instagram V1 Dataset Testing, instagram-v1.jpg (1080x1350 Solid Golden-Yellow #F3C14E Canvas, No Text or Card Elements), 1080x1350px (4:5 Portrait Aspect Ratio) Instagram Feed Format, Solid Golden-Yellow Color Field (#F3C14E / RGB 243, 193, 78)

### Community 81 - "LinkedIn v1 Fixture Asset"
Cohesion: 0.67
Nodes (4): Uniform Deep Navy / Prussian Blue Solid Fill (#0B3E5D, RGB 11, 62, 93), LinkedIn v1 Fixture Image (1200x1200 1:1 Uniform #0B3E5D Canvas, No Text or Card Elements), LinkedIn Square Graphic Placeholder / Test Dataset Fixture Asset, 1:1 Square Canvas Layout (1200x1200 px Blank Surface, Zero Typography or UI Card Structure)

### Community 82 - "Lab 1 & Observability Mapping"
Cohesion: 0.67
Nodes (3): Lab 1: LLMs, Tool Calling, Harness & Agent Loop, Russell & Norvig Agent Definition, Context Engineering & Observability (B18)

### Community 83 - "Lab 6 & Streaming Mapping"
Cohesion: 0.67
Nodes (3): Lab 6: Short-Term Memory (Checkpointers) & Streaming, Checkpointer & Store Memory Architecture (B08), Streamlit Interface & Streaming (B17)

## Ambiguous Edges - Review These
- `Researcher Deep Agent (B10)` → `CONTENT OS System Prompts — Evaluator Extracts`  [AMBIGUOUS]
  DOCS/CONTENT_OS_Prompt_Book.md · relation: references

## Knowledge Gaps
- **76 isolated node(s):** `contentos`, `Platform Profiles (LinkedIn & Instagram)`, `OpenRouter Model Layer (B01)`, `Pydantic Contracts, State & Validators (B03)`, `Eval-First LangSmith Datasets (B04)` (+71 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 720 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **19 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CheckResult` connect `CheckResult & Assertions` to `Fail-Closed Eval Gate Demo`, `Reusable Gate Retry Subgraph`, `Tool Output Verification`, `Deterministic Eval Checks`, `Pydantic Output Contracts`, `Content Validation & Pillow`, `JudgeResult Schema Validation`, `Unicode Text Validators`, `Tool Output Self-Checks`, `Run Gate Core Execution`, `Agents Offline Safety Demo`, `GateState & Policy Models`, `Gate Constraint Aggregators`?**
  _High betweenness centrality (0.022) - this node is a cross-community bridge._
- **Are the 21 inferred relationships involving `CheckResult` (e.g. with `main()` and `build_gate_subgraph()`) actually correct?**
  _`CheckResult` has 21 INFERRED edges - model-reasoned connections that need verification._
- **What connects `contentos`, `Platform Profiles (LinkedIn & Instagram)`, `OpenRouter Model Layer (B01)` to the rest of the system?**
  _76 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Dataset Manifest & Splits` be split into smaller, more focused modules?**
  _Cohesion score 0.05096153846153846 - nodes in this community are weakly interconnected._
- **Why does `env_str()` connect `OpenRouter LLM & Settings` to `Framework-Free Agent Loop`, `LangSmith Dataset Builder`, `OpenEvals LLM Judges`, `Read-Only Metrics SQLite DB`, `Eval & Smoke CLI Scripts`, `Project Path Resolution`, `JSONL Token Usage Telemetry`, `Content Validation & Pillow`, `Approval-Gated Publisher`, `SSRF-Safe Web & Tavily`, `SQLite Async Checkpointers`, `Memory Vector Embeddings`, `Multi-Server MCP Config`, `Memory Store & Checkpoints`?**
  _High betweenness centrality (0.022) - this node is a cross-community bridge._
- **Should `Framework-Free Agent Loop` be split into smaller, more focused modules?**
  _Cohesion score 0.07191961924907457 - nodes in this community are weakly interconnected._

### Low-confidence Hints
_AMBIGUOUS edges — the extractor was unsure. Verify before acting on these._

- **What is the exact relationship between `Researcher Deep Agent (B10)` and `CONTENT OS System Prompts — Evaluator Extracts`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._