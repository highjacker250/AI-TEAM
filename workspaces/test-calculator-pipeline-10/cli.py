import sys
from calculator import add, subtract, multiply, divide


def display_menu() -> None:
    """Display the calculator menu options."""
    print("\n" + "=" * 30)
    print("     PYTHON CALCULATOR CLI")
    print("=" * 30)
    print("1. Add")
    print("2. Subtract")
    print("3. Multiply")
    print("4. Divide")
    print("5. Exit")
    print("-" * 30)


def get_numbers() -> tuple[float, float]:
    """Prompt the user for two numbers and return them."""
    while True:
        try:
            a = float(input("Enter first number: "))
            b = float(input("Enter second number: "))
            return a, b
        except ValueError:
            print("Invalid input. Please enter valid numeric values.")


def main() -> None:
    """Run the interactive calculator CLI loop."""
    while True:
        display_menu()
        choice = input("Select an operation (1-5): ").strip()

        if choice == "5":
            print("\nExiting calculator. Goodbye!\n")
            sys.exit(0)

        if choice in ("1", "2", "3", "4"):
            a, b = get_numbers()
            result = None
            try:
                if choice == "1":
                    result = add(a, b)
                    op_str = f"{a} + {b}"
                elif choice == "2":
                    result = subtract(a, b)
                    op_str = f"{a} - {b}"
                elif choice == "3":
                    result = multiply(a, b)
                    op_str = f"{a} * {b}"
                elif choice == "4":
                    result = divide(a, b)
                    op_str = f"{a} / {b}"

                print(f"\nResult: {op_str} = {result}")
            except ZeroDivisionError as e:
                print(f"\nError: Division by zero is not allowed. ({e})")
        else:
            print("\nInvalid choice. Please select a valid option from the menu (1-5).")


if __name__ == "__main__":
    main()