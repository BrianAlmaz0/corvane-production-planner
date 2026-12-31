"""Live smoke tests. Run after starting the API on 127.0.0.1:8432."""

import json
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(route, body=None, expected=200):
    payload = json.dumps(body).encode() if body is not None else None
    req = Request(
        "http://127.0.0.1:8432/api/" + route, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urlopen(req, timeout=300) as response:
            assert response.status == expected
            return json.load(response)
    except HTTPError as error:
        if error.code != expected:
            raise
        return json.load(error)


def check():
    examples = request("snapshot")["examples"]
    base = request("schedule")
    assert request("dashboard")["metrics"] == base["metrics"]
    assert len(request("orders")) == 22
    assert request("orders/4110")["due"] == "2027-01-14"
    request("orders/1", expected=404)
    request("plan", {"deadlines": {"999": "2027-01-12"}}, 422)
    request("plan", {"deadlines": {"4110": "2027-01-19"}}, 422)
    request(
        "plan",
        {"outages": [{"line": "B1", "start": "2027-01-12 12:00", "end": "2027-01-12 10:00"}]},
        422,
    )
    print("baseline", base["metrics"])
    for name in ("halvard", "outage", "regular"):
        preview = request("scenarios/compare", {"proposed": examples[name]})
        assert preview["current"] == base
        after = preview["proposed"]
        assert request("plan", after["scenario"]) == after
        print(name, after["metrics"], preview["commitments"]["newly_late"], preview["requests"])
        if name == "outage":
            outage = examples[name]["outages"][0]
            assert all(
                t["line"] != outage["line"]
                or t["end"] <= "2027-01-11 08:00"
                or t["start"] >= "2027-01-11 14:00"
                for t in after["plan"]["operations"]
            )
        if name == "regular":
            assert after["metrics"]["overtime_minutes"] == 0
        if name == "halvard":
            assert preview["requests"][0]["production_met"]
            assert not preview["requests"][0]["delivery_confirmed"]
            reverse = request("scenarios/compare", {"current": after["scenario"], "proposed": {}})
            assert reverse["current"] == after and reverse["proposed"] == base
    start = perf_counter()
    assert request("plan", {}) == base
    print("Cached plan round trip (ms)", round((perf_counter() - start) * 1000))


if __name__ == "__main__":
    check()
