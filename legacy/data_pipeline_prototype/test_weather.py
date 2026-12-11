from weather_fetch import fetch_weather


def main():
    result = fetch_weather(10.2, 65.0)

    print()
    print("=" * 50)
    print("       VARUNA - WEATHER MODULE TEST")
    print("=" * 50)

    for key, value in result.items():
        print(f"{key}: {value}")

    print("=" * 50)


if __name__ == "__main__":
    main()
