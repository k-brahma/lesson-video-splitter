"""
Test runner script for the splitter module.
Runs all tests and provides a summary of results.
"""

import subprocess
import sys
from pathlib import Path

def run_tests():
    """Run all tests and provide summary."""
    print("=" * 60)
    print("Running Splitter Module Tests")
    print("=" * 60)
    
    # Test categories
    test_categories = [
        ("Core CSV Handler", "tests/test_splitter/test_core/test_csv_handler.py"),
        ("Core Commands", "tests/test_splitter/test_core/test_commands.py"),
        ("Core File Processor", "tests/test_splitter/test_core/test_file_processor.py"),
        ("AI Splitter", "tests/test_splitter/test_ai_splitter.py"),
        ("Integration Tests", "tests/test_splitter/test_integration.py"),
    ]
    
    results = []
    
    for category, test_path in test_categories:
        print(f"\n{category}:")
        print("-" * 40)
        
        # Run tests for this category
        result = subprocess.run(
            [sys.executable, "-m", "pytest", test_path, "-v", "--tb=no", "--no-header"],
            capture_output=True,
            text=True
        )
        
        # Parse output
        lines = result.stdout.split('\n')
        passed = failed = 0
        
        for line in lines:
            if "PASSED" in line:
                passed += 1
            elif "FAILED" in line:
                failed += 1
                print(f"  FAILED: {line.split('::')[-1].split(' ')[0]}")
        
        if passed > 0 or failed > 0:
            results.append((category, passed, failed))
            print(f"  Passed: {passed}")
            print(f"  Failed: {failed}")
        else:
            print("  No tests found or error running tests")
    
    # Summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    
    total_passed = sum(r[1] for r in results)
    total_failed = sum(r[2] for r in results)
    
    for category, passed, failed in results:
        status = "OK" if failed == 0 else "WARN"
        print(f"[{status}] {category}: {passed} passed, {failed} failed")
    
    print("-" * 60)
    print(f"Total: {total_passed} passed, {total_failed} failed")
    
    if total_failed == 0:
        print("\nAll tests passed!")
    else:
        print(f"\n{total_failed} tests need attention")
        print("\nTo fix failing tests, run:")
        print("  pytest tests/test_splitter/ -v --tb=short")
    
    return total_failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)