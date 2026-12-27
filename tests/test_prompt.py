import pytest
from conftest import FakeDriver

from tillu import prompt
from tillu.driver import Element, Rect


def link(label, role="link", **k):
    return Element(role, label, Rect(200, 150, 100, 20), **k)


def listed(task, elements):
    """The lines about controls, without the places."""
    said = prompt.user_message(task, FakeDriver(elements=elements).frame(), [], [])
    return [line.split(" at ")[0] for line in said.split("exact centres:\n")[1].splitlines()]


LINKS = [link(f"Story {n}") for n in range(100)]


def test_a_short_list_is_passed_on_as_it_is():
    elements = [link("File", "menu"), link("Search", "text field", focused=True), *LINKS[:58]]
    said = prompt.user_message("read story 7", FakeDriver(elements=elements).frame(), [], [])
    lines = ['menu "File" at 150,220', 'text field "Search" at 150,220 (focused)']
    lines += [f'link "Story {n}" at 150,220' for n in range(58)]
    assert said == ("Task: read story 7\n\nApp in front: Notes, window “Window”\n\n"
                    "Controls macOS reports, with their exact centres:\n" + "\n".join(lines))


def test_a_long_list_without_a_hint_keeps_the_first_ones():
    assert listed("sum this up for me", LINKS) == [f'link "Story {n}"' for n in range(60)]


@pytest.mark.parametrize("task, label", [
    ("open the comments", "Comment"), ("open the comment", "42 comments"), ("play the doomsday trailer", "Doomsday"),
    ("show my batteries", "Battery"), ("sort by movies", "Movie"), ("stop playing", "Play"),
    ("change the Setting", "Settings"),
])
def test_a_control_the_request_names_is_kept_however_deep_it_is(task, label):
    lines = listed(task, [*LINKS, link(label)])
    assert lines == [f'link "Story {n}"' for n in range(59)] + [f'link "{label}"']


def test_small_words_do_not_count():
    lines = listed("turn it on for the two of us", [*LINKS, link("Do it on the go")])
    assert 'link "Do it on the go"' not in lines


def test_more_words_in_common_count_more():
    others = [link(f"Trailer {n}") for n in range(80)]
    lines = listed("play the final doomsday trailer", [*others, link("Doomsday | Final Trailer")])
    assert len(lines) == 60 and lines[-1] == 'link "Doomsday | Final Trailer"'


def test_fields_and_the_focused_control_are_kept_and_menus_go_first():
    menus = [link(f"Menu {n}", "menu") for n in range(9)]
    lines = listed("sum this up for me", [*menus, *LINKS[:59], link("Name", "text field"), link("Row", "row", focused=True)])
    assert lines == [f'link "Story {n}"' for n in range(58)] + ['text field "Name"', 'row "Row"']
    lines = listed("open menu 3", [*menus, *LINKS])
    assert lines[:2] == ['menu "Menu 0"', 'menu "Menu 1"'] and len(lines) == 60  # they share a word with the request


def test_what_a_password_field_holds_plays_no_part():
    hidden = link("", "button", value="doomsday", secure=True)
    assert 'button ""' not in listed("play doomsday", [*LINKS, hidden])
