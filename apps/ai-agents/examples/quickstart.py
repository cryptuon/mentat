#!/usr/bin/env python3
"""
Quickstart example for Mentat AI Agents.

This script demonstrates how to use the agent system to create a prediction market.
"""

import argparse
import sys

import dspy
from loguru import logger

from mentat_agents.config import get_settings
from mentat_agents.orchestrator import SyncOrchestrator
from mentat_agents.types import MarketTopic


def main(offline: bool = False) -> None:
    """Run quickstart example."""
    # Configure logging
    logger.add("quickstart.log", rotation="10 MB", level="INFO")
    logger.info("Starting Mentat AI Agents Quickstart")

    if offline:
        get_settings().use_simllm()
        dspy.configure(adapter=dspy.ChatAdapter())

    # Initialize orchestrator
    orchestrator = SyncOrchestrator()

    # Define example topics
    topics = [
        MarketTopic(
            category="Crypto",
            keywords=["Bitcoin", "price", "$100,000"],
            context="Will Bitcoin reach $100,000 by December 31, 2025?",
        ),
        MarketTopic(
            category="Politics",
            keywords=["US", "election", "2024"],
            context="Will the incumbent party win the 2024 US presidential election?",
        ),
        MarketTopic(
            category="Tech",
            keywords=["AI", "GPT-5", "release"],
            context="Will OpenAI release GPT-5 before the end of 2025?",
        ),
    ]

    # Process each topic
    for i, topic in enumerate(topics, 1):
        print(f"\n{'=' * 80}")
        print(f"Example {i}/{len(topics)}: {topic.category}")
        print(f"{'=' * 80}")
        print(f"Context: {topic.context}\n")

        try:
            # Create market draft
            logger.info(f"Processing topic {i}: {topic.category}")

            if offline:
                agents = orchestrator._orchestrator
                lms = [agents.scout.lm, agents.draft.lm, agents.validator.lm]
                starts = [len(lm.history) for lm in lms]
            result = orchestrator.create_market_draft(
                topic=topic,
                user_id="quickstart-demo",
                deadline_days=365,
                auto_submit=False,  # Don't submit in demo
            )

            # Display results
            if offline and not result["success"]:
                raise RuntimeError(" ".join(result["errors"]))
            if result["success"]:
                draft = result["draft"]
                validation = result["validation"]

                print("✅ Draft Generated Successfully\n")
                if offline:
                    calls = [c for lm, n in zip(lms, starts) for c in lm.history[n:]]
                    for field in ("prompt_tokens", "completion_tokens"):
                        print(field, sum(call["usage"][field] for call in calls))

                print(f"Question: {draft['question_text']}")
                print(f"Summary:  {draft['summary']}\n")

                print("Outcomes:")
                for outcome in draft["outcomes"]:
                    print(f"  • {outcome['label']}")

                print("\nTrigger Condition:")
                print(f"  {draft['trigger_condition']}\n")

                print("Primary Sources:")
                for source in draft["primary_sources"][:3]:
                    print(f"  • {source}")

                print("\nValidation Results:")
                print(f"  Valid:   {validation['is_valid']}")
                print(f"  Quality: {validation['quality_score']:.2f}")
                print(f"  Safety:  {validation['safety_score']:.2f}")
                print(f"  Clarity: {validation['clarity_score']:.2f}")

                if validation["errors"]:
                    print("\n  Errors:")
                    for error in validation["errors"]:
                        print(f"    ❌ {error}")

                if validation["warnings"]:
                    print("\n  Warnings:")
                    for warning in validation["warnings"]:
                        print(f"    ⚠️  {warning}")

                if validation["suggestions"]:
                    print("\n  Suggestions:")
                    for suggestion in validation["suggestions"][:3]:
                        print(f"    💡 {suggestion}")

                print("\nAI Rationale (excerpt):")
                rationale = draft["ai_rationale"]
                print(f"  {rationale[:200]}...")

            else:
                print("❌ Draft Generation Failed")
                print(f"Errors: {result['errors']}")

        except Exception as e:
            if offline:
                raise
            logger.error(f"Failed to process topic {i}: {e}")
            print(f"❌ Error: {e}")

        if not offline:
            input("\nPress Enter to continue to next example...")

    print(f"\n{'=' * 80}")
    print("Quickstart Complete!")
    print(f"{'=' * 80}")
    print("\nNext steps:")
    print("1. Review the generated drafts above")
    print("2. Check 'quickstart.log' for detailed logs")
    print("3. Try modifying topics in this script")
    print("4. Set auto_submit=True to send to backend")
    print("\nSee apps/ai-agents/README.md for more examples.")


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════════════════════╗
    ║                  Mentat AI Agents Quickstart                ║
    ║                                                              ║
    ║  This demo generates prediction markets using AI agents:    ║
    ║  • Scout Agent - Research data sources                      ║
    ║  • Draft Agent - Generate market questions                  ║
    ║  • Validator Agent - Check quality & safety                 ║
    ╚══════════════════════════════════════════════════════════════╝
    """)

    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Use a local simllm server")
    args = parser.parse_args()
    if not args.offline:
        print("\n⚠️  Note: This requires OPENAI_API_KEY or ANTHROPIC_API_KEY in .env\n")

    try:
        main(args.offline)
    except KeyboardInterrupt:
        print("\n\nQuickstart interrupted by user.")
    except Exception as e:
        logger.error(f"Quickstart failed: {e}")
        print(f"\n❌ Fatal error: {e}")
        if args.offline:
            sys.exit(1)
        print("\nMake sure you have:")
        print("  1. Set OPENAI_API_KEY in .env")
        print("  2. Installed dependencies: pip install -r requirements.txt")
        sys.exit(1)
