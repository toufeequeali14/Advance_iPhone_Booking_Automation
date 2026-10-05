"""
Task Manager for iPhone Automation
Manages concurrent execution of multiple automation tasks
Handles task queuing, execution, and result collection
"""

import asyncio
import logging
import json
from typing import List, Dict, Any, Optional
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from user_config import UserTaskConfig
from main import run_automation
from element_finder import setup_logger

logger = setup_logger(__name__, logging.INFO)


# ===== TASK MANAGER CLASS =====

class TaskManager:
    """
    Manages concurrent automation tasks
    Handles execution, result tracking, and reporting
    """

    def __init__(self, max_concurrent: int = 5, output_dir: str = "results"):
        """
        Initialize task manager

        Args:
            max_concurrent: Maximum concurrent tasks
            output_dir: Directory to save results
        """
        self.max_concurrent = max_concurrent
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)

        self.tasks: List[UserTaskConfig] = []
        self.results: Dict[str, Dict[str, Any]] = {}
        self.failed_tasks: List[str] = []
        self.successful_tasks: List[str] = []

        logger.info(f"✅ Task Manager initialized (max concurrent: {max_concurrent})")

    def add_task(self, config: UserTaskConfig):
        """Add task to queue"""
        self.tasks.append(config)
        logger.info(f"Added task: {config.task_id}")

    def add_multiple_tasks(self, configs: List[UserTaskConfig]):
        """Add multiple tasks to queue"""
        for config in configs:
            self.add_task(config)
        logger.info(f"Added {len(configs)} tasks to queue")

    async def execute_all(
            self,
            headless: bool = True,
            screenshot_on_error: bool = True
    ) -> Dict[str, Any]:
        """
        Execute all queued tasks with concurrency control

        Args:
            headless: Run browser in headless mode
            screenshot_on_error: Capture screenshot on error

        Returns:
            Dict with summary results
        """

        logger.info("=" * 80)
        logger.info(f"🚀 STARTING BATCH EXECUTION")
        logger.info(f"Total tasks: {len(self.tasks)}")
        logger.info(f"Max concurrent: {self.max_concurrent}")
        logger.info("=" * 80)

        start_time = datetime.now()

        # Create semaphore for concurrency control
        semaphore = asyncio.Semaphore(self.max_concurrent)

        # Create task execution coroutines
        execution_tasks = [
            self._execute_task_with_limit(
                config,
                semaphore,
                headless=headless,
                screenshot_on_error=screenshot_on_error
            )
            for config in self.tasks
        ]

        # Execute all tasks concurrently
        await asyncio.gather(*execution_tasks, return_exceptions=True)

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        # Generate summary
        summary = self._generate_summary(duration)

        logger.info("=" * 80)
        logger.info("📊 BATCH EXECUTION SUMMARY")
        logger.info("=" * 80)
        logger.info(f"Total tasks: {summary['total_tasks']}")
        logger.info(f"Successful: {summary['successful']}")
        logger.info(f"Failed: {summary['failed']}")
        logger.info(f"Success rate: {summary['success_rate']:.1f}%")
        logger.info(f"Duration: {duration:.1f}s")
        logger.info(f"Avg time per task: {summary['avg_time_per_task']:.1f}s")
        logger.info("=" * 80)

        # Save results
        await self._save_results(summary)

        return summary

    async def _execute_task_with_limit(
            self,
            config: UserTaskConfig,
            semaphore: asyncio.Semaphore,
            headless: bool = True,
            screenshot_on_error: bool = True
    ):
        """Execute single task with semaphore-based concurrency control"""

        async with semaphore:
            task_id = config.task_id
            logger.info(f"\n▶️  Starting task: {task_id}")

            try:
                result = await run_automation(
                    config=config,
                    headless=headless,
                    screenshot_on_error=screenshot_on_error
                )

                self.results[task_id] = result

                if result.get("status") == "success":
                    self.successful_tasks.append(task_id)
                    logger.info(f"✅ Task completed successfully: {task_id}")
                    if "order_number" in result:
                        logger.info(f"   Order: {result['order_number']}")
                else:
                    self.failed_tasks.append(task_id)
                    logger.error(f"❌ Task failed: {task_id}")
                    if "error" in result:
                        logger.error(f"   Error: {result['error']}")

            except Exception as e:
                self.failed_tasks.append(task_id)
                self.results[task_id] = {
                    "status": "failed",
                    "error": str(e),
                    "task_id": task_id
                }
                logger.error(f"❌ Task exception: {task_id}")
                logger.error(f"   Error: {str(e)}")

    def _generate_summary(self, duration: float) -> Dict[str, Any]:
        """Generate execution summary"""

        total_tasks = len(self.tasks)
        successful = len(self.successful_tasks)
        failed = len(self.failed_tasks)

        success_rate = (successful / total_tasks * 100) if total_tasks > 0 else 0
        avg_time = duration / total_tasks if total_tasks > 0 else 0

        return {
            "timestamp": datetime.now().isoformat(),
            "total_tasks": total_tasks,
            "successful": successful,
            "failed": failed,
            "success_rate": success_rate,
            "duration_seconds": duration,
            "avg_time_per_task": avg_time,
            "successful_task_ids": self.successful_tasks,
            "failed_task_ids": self.failed_tasks,
            "results": self.results
        }

    async def _save_results(self, summary: Dict[str, Any]):
        """Save results to JSON file"""

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        results_file = self.output_dir / f"results_{timestamp}.json"

        try:
            with open(results_file, "w") as f:
                json.dump(summary, f, indent=2, default=str)

            logger.info(f"📁 Results saved to: {results_file}")

            # Also save CSV summary
            await self._save_csv_summary(summary)

        except Exception as e:
            logger.error(f"Failed to save results: {e}")

    async def _save_csv_summary(self, summary: Dict[str, Any]):
        """Save CSV summary of results"""

        import csv

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_file = self.output_dir / f"summary_{timestamp}.csv"

        try:
            with open(csv_file, "w", newline="") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["task_id", "status", "order_number", "product", "color", "storage", "error"]
                )
                writer.writeheader()

                for task_id, result in summary.get("results", {}).items():
                    writer.writerow({
                        "task_id": task_id,
                        "status": result.get("status", "unknown"),
                        "order_number": result.get("order_number", ""),
                        "product": result.get("product", ""),
                        "color": result.get("color_selected", ""),
                        "storage": result.get("storage_selected", ""),
                        "error": result.get("error", "")
                    })

            logger.info(f"📊 CSV summary saved to: {csv_file}")

        except Exception as e:
            logger.error(f"Failed to save CSV summary: {e}")


# ===== BATCH TASK BUILDER =====

def create_batch_tasks(
        base_task_id: str,
        target_product: str,
        colors: List[str],
        storages: List[str],
        quantities: Dict[str, int] = None,
        **kwargs
) -> List[UserTaskConfig]:
    """
    Create a batch of tasks with different color/storage combinations

    Args:
        base_task_id: Base task ID (will be suffixed)
        target_product: Target product (iphoneduo, iphone18pro, etc.)
        colors: List of colors
        storages: List of storages
        quantities: Optional dict of {color: quantity} combinations
        **kwargs: Additional arguments passed to create_task_config

    Returns:
        List of UserTaskConfig instances
    """

    from main import create_task_config

    configs = []
    task_counter = 0

    if not quantities:
        quantities = {color: 1 for color in colors}

    for color in colors:
        qty = quantities.get(color, 1)

        for i in range(qty):
            task_id = f"{base_task_id}_{task_counter:03d}"

            config = create_task_config(
                task_id=task_id,
                target_product=target_product,
                color=color,
                storage=storages[i % len(storages)],  # Cycle through storages
                **kwargs
            )

            configs.append(config)
            task_counter += 1

    logger.info(f"Created batch of {len(configs)} tasks")
    return configs


# ===== EXAMPLE BATCH CONFIGURATIONS =====

async def example_batch_execution():
    """Example batch execution"""

    from main import create_task_config

    # Initialize manager
    manager = TaskManager(max_concurrent=5, output_dir="results")

    # Example 1: Multiple iPhone Duo orders
    logger.info("\n📦 Creating iPhone Duo batch...")
    duo_tasks = create_batch_tasks(
        base_task_id="duo_batch",
        target_product="iphoneduo",
        colors=["starwhite", "nightsky"],
        storages=["256gb", "512gb"],
        quantities={"starwhite": 3, "nightsky": 2},
        applecare=False
    )
    manager.add_multiple_tasks(duo_tasks)

    # Example 2: Multiple iPhone 18 Pro orders
    logger.info("\n📦 Creating iPhone 18 Pro batch...")
    pro_tasks = create_batch_tasks(
        base_task_id="pro_batch",
        target_product="iphone18pro",
        colors=["spaceblack", "silverwhite"],
        storages=["256gb", "512gb"],
        quantities={"spaceblack": 2, "silverwhite": 2},
        applecare=True,
        size="6.3inch"
    )
    manager.add_multiple_tasks(pro_tasks)

    # Execute all tasks
    summary = await manager.execute_all(
        headless=True,
        screenshot_on_error=True
    )

    return summary


# ===== CLI ENTRY POINT =====

async def main():
    """Main entry point for task manager"""

    import argparse

    parser = argparse.ArgumentParser(
        description="Task Manager - Run batch iPhone automation",
        epilog="Example: python task_manager.py --example batch"
    )

    parser.add_argument(
        "--example",
        type=str,
        choices=["batch"],
        help="Run example batch execution"
    )

    parser.add_argument(
        "--max-concurrent",
        type=int,
        default=5,
        help="Maximum concurrent tasks"
    )

    parser.add_argument(
        "--display",
        action="store_true",
        help="Show browser windows"
    )

    args = parser.parse_args()

    if args.example == "batch":
        await example_batch_execution()
    else:
        print("Use --help for usage information")


if __name__ == "__main__":
    asyncio.run(main())