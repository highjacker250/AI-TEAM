import sys
from calculator import Calculator


def get_number(prompt: str) -> float:
    """Prompt the user for a valid float number."""
    while True:
        try:
            return float(input(prompt))
        except ValueError:
            print("Invalid input. Please enter a valid number.")
        except (KeyboardInterrupt, EOFError):
            print("\nExiting program.")
            sys.exit(0)


def main() -> None:
    """Run the interactive command-line interface for the calculator."""
    calc = Calculator()

    print("=== Simple Calculator CLI ===")
    print("Available operations:")
    print("  1. Add (+)")
    print("  2. Subtract (-)")
    print("  3. Multiply (*)")
    print("  4. Divide (/)")
    print("  Type 'quit' or 'exit' to quit at any time.\n")

    operations = {
        "1": ("add", calc.add),
        "+": ("add", calc.add),
        "2": ("subtract", calc.subtract),
        "-": ("subtract", calc.subtract),
        "3": ("multiply", calc.multiply),
        "*": ("multiply", calc.multiply),
        "4": ("divide", calc.divide),
        "/": ("divide", calc.divide),
    }

    while True:
        try:
            choice = input("Enter operation (1-4, +, -, *, / or quit): ").strip().lower()
            
            if choice in ("quit", "exit", "q"):
                print("Goodbye!")
                break

            if choice not in operations:
                print("Invalid operation. Please try again.")
                continue

            op_name, op_func = operations[choice]
            
            a = get_number("Enter first number: ")
            b = get_number("Enter second number: ")

            try:
                result = op_func(a, b)
                print(f"Result: {a} {choice} {b} = {result}\n")
            except ZeroDivisionError as e:
                print(f"Error: {e}\n")

        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break
        except Exception as e:
            print(f"An unexpected error occurred: {e}\n")


if __name__ == "__main__":
    main()