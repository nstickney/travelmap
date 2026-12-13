import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date

LOCATIONS_FILE = "site/locations.json"
PEOPLE_FILE = "site/people.json"


def load_people():
    with open(PEOPLE_FILE, "r") as f:
        return list(json.load(f).keys())


MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]

DATE_FORMATS = [
    # 2024, 2024-06, 2024-jun, 2024-06-15, 2024-jun-15
    r"(?P<y>\d{4})(-(?P<m>\d{1,2}|[a-z]+)(-(?P<d>\d{1,2}))?)?",
    # June 2024, Jun 15, 2024
    r"(?P<m>[a-z]+)\.?\s+((?P<d>\d{1,2}),?\s+)?(?P<y>\d{4})",
]


def parse_month(month):
    if month.isdigit():
        return int(month)
    matches = [i for i, name in enumerate(MONTHS, 1) if name.startswith(month)]
    if len(month) < 3 or not matches:
        raise ValueError(f"unknown month '{month}'")
    return matches[0]


def normalize_date(date_str):
    """Return YYYY[-MM[-DD]], the only form map.js reads, or raise ValueError."""
    date_str = date_str.strip().lower()
    if date_str == "present":
        return date_str

    for date_format in DATE_FORMATS:
        match = re.fullmatch(date_format, date_str)
        if match:
            break
    else:
        raise ValueError(f"unrecognized date '{date_str}'")

    year, month, day = match["y"], match["m"], match["d"]
    if not month:
        return year
    # date() rejects impossible months and days
    parsed = date(int(year), parse_month(month), int(day or 1))
    return parsed.isoformat() if day else parsed.isoformat()[:7]


def load_data():
    if os.path.exists(LOCATIONS_FILE):
        with open(LOCATIONS_FILE, "r") as f:
            return json.load(f)
    return []


def save_data(data):
    with open(LOCATIONS_FILE, "w") as f:
        json.dump(data, f, indent=4)


def get_input(prompt, default=None):
    if default:
        val = input(f"{prompt} [{default}]: ").strip()
        return val if val else default
    return input(f"{prompt}: ").strip()


def get_date(prompt, optional=False):
    while True:
        value = get_input(prompt)
        if optional and not value:
            return None
        try:
            return normalize_date(value)
        except ValueError as e:
            print(f"Invalid date: {e}. Try '2024', '2024-06' or 'Jun 15, 2024'.")


def search_location(query):
    """Search for coordinates using the Photon (OSM) API."""
    encoded_query = urllib.parse.quote(query)
    url = f"https://photon.komoot.io/api/?q={encoded_query}"

    try:
        with urllib.request.urlopen(url) as response:
            data = json.loads(response.read().decode())
            return data.get("features", [])
    except Exception as e:
        print(f"Error searching for location: {e}")
        return []


def select_visitors():
    people = load_people()
    print("\nSelect people (comma-separated numbers, e.g., 1,2,5):")
    for i, person in enumerate(people, 1):
        print(f"{i}. {person}")

    while True:
        try:
            choices = get_input("Visitors")
            indices = [int(x.strip()) - 1 for x in choices.split(",")]
            selected = [
                people[i] for i in indices if 0 <= i < len(people)
            ]
            if selected:
                return selected
            print("Please select at least one person.")
        except (ValueError, IndexError):
            print("Invalid input. Use numbers like 1, 2, 3.")


def add_visit():
    data = load_data()
    data.sort(key=lambda x: x["name"].lower())

    print("\n--- Add New Visit ---")
    print("0. [Add New Location]")
    for i, loc in enumerate(data, 1):
        print(f"{i}. {loc['name']}")

    choice = get_input("Select location", "0")

    location = None
    if choice == "0":
        query = get_input(
            "Search for location (e.g., 'Paris, France' or 'Grand Canyon')"
        )
        results = search_location(query)

        if results:
            print("\nSelect the correct location:")
            for i, res in enumerate(results[:5], 1):
                props = res["properties"]
                # Build context string
                context = [
                    props.get(k) for k in ["city", "state", "country"] if props.get(k)
                ]
                context_str = f" ({', '.join(context)})" if context else ""
                name = (
                    props.get("name")
                    or props.get("street")
                    or props.get("city")
                    or "Unknown Location"
                )
                print(f"{i}. {name}{context_str}")
            print(f"{len(results[:5]) + 1}. [Manual Entry]")

            res_choice = get_input("Choice", "1")
            try:
                idx = int(res_choice) - 1
                if idx < len(results[:5]):
                    res = results[idx]
                    props = res["properties"]
                    coords = res["geometry"]["coordinates"]

                    # Create context string for the name
                    context = [
                        props.get(k) for k in ["city", "country"] if props.get(k)
                    ]
                    display_name = props.get("name") or "Unknown Location"
                    if context:
                        display_name += f", {', '.join(context)}"

                    location = {
                        "name": display_name,
                        "lat": coords[1],
                        "lng": coords[0],
                        "lived": [],
                        "visits": [],
                    }
                    data.append(location)
                else:
                    # Fall back to manual entry
                    raise ValueError
            except (ValueError, IndexError):
                # Manual entry fallback
                name = get_input("Location Name")
                lat = float(get_input("Latitude"))
                lng = float(get_input("Longitude"))
                location = {
                    "name": name,
                    "lat": lat,
                    "lng": lng,
                    "lived": [],
                    "visits": [],
                }
                data.append(location)
        else:
            print("No locations found. Manual entry:")
            name = get_input("Location Name")
            lat = float(get_input("Latitude"))
            lng = float(get_input("Longitude"))
            location = {"name": name, "lat": lat, "lng": lng, "lived": [], "visits": []}
            data.append(location)
    else:
        try:
            location = data[int(choice) - 1]
        except (ValueError, IndexError):
            print("Invalid choice.")
            return

    visitors = select_visitors()

    print("\nType of entry:")
    print("1. Visit (Default)")
    print("2. Lived")
    entry_type = get_input("Choice", "1")

    is_range = get_input("Is this a date range? (y/n)", "n").lower() == "y"

    entry = {"visitors": visitors}
    if is_range:
        entry["start"] = get_date("Start Date (e.g., '2024-08' or 'Aug 1, 2024')")

        end = get_date("End Date (leave blank for 'Present')", optional=True)
        if end:
            entry["end"] = end
    else:
        entry["date"] = get_date(
            "Date (e.g., '2024', '2024-06', '2024-06-15', 'June 2024', 'Jun 15, 2024')"
        )

    if entry_type == "2":
        if "lived" not in location:
            location["lived"] = []
        location["lived"].append(entry)
    else:
        if "visits" not in location:
            location["visits"] = []
        location["visits"].append(entry)

    print("\n--- Sanity Check ---")
    print(json.dumps(location, indent=4))
    confirm = get_input("Confirm adding this entry? (y/n)", "y").lower()

    if confirm == "y":
        save_data(data)
        print(f"\nSuccessfully added entry to {location['name']}!")
    else:
        print("\nEntry discarded. Restarting...")
        add_visit()  # Restart the process


if __name__ == "__main__":
    try:
        add_visit()
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(0)
