def add(a: float, b: float) -> float:
    """Add two numbers."""
    return a + b


def subtract(a: float, b: float) -> float:
    """Subtract the second number from the first."""
    return a - b


def multiply(a: float, b: float) -> float:
    """Multiply two numbers."""
    return a * b


def divide(a: float, b: float) -> float:
    """Divide the first number by the second.

    Raises:
        ZeroDivisionError: If the divisor (b) is zero.
    """
    if b == 0:
        raise ZeroDivisionError("division by zero is not allowed.")
    return a / b


def main() -> None:
    """Run an interactive command loop for the calculator."""
    print("Welcome to the Python Calculator CLI!")
    print("Available operations: add, subtract, multiply, divide")
    print("Type 'quit' or 'exit' to end the program.\n")

    operations = {
        "add": add,
        "subtract": subtract,
        "multiply": multiply,
        "divide": divide,
    }

    while True:
        try:
            choice = input("Enter operation (add, subtract, multiply, divide): ").strip().lower()
            
            if choice in ("quit", "exit"):
                print("Exiting calculator. Goodbye!")
                break

            if choice not in operations:
                print(f"Unknown operation '{choice}'. Please choose from add, subtract, multiply, divide.")
                continue

            num1_str = input("Enter first number: ").strip()
            if num1_str.lower() in ("quit", "exit"):
                print("Exiting calculator. Goodbye!")
                break

            num2_str = input("Enter second number: ").strip()
            if num2_str.lower() in ("quit", "exit"):
                print("Exiting calculator. Goodbye!")
                break

            try:
                num1 = float(num1_str)
                num2 = float(num2_str)
            except ValueError:
                print("Invalid input: please enter valid numeric values.")
                continue

            operation_func = operations[choice]
            result = operation_func(num1, num2)
            print(f"Result: {result}\n")

        except ZeroDivisionError as e:
            print(f"Error: {e}\n")
        except (KeyboardInterrupt, EOFError):
            print("\nExiting calculator. Goodbye!")
            break


if __name__ == "__main__":
    main()