import json
from collections import Counter


def main():
    snap = "C:/Users/micha/PycharmProjects/swiss-media-robots/data/results/robots_2026-12-07.json"

    with open(snap, "r", encoding="u8") as file:
        data = json.load(file)["results"]

        print(len(data))

        language_counts = Counter(item.get("language") for item in data)
        print(language_counts)

        print("\n")

        canton_counts = Counter(item.get("canton") for item in data)
        print(canton_counts)


if __name__ == "__main__":
    main()
