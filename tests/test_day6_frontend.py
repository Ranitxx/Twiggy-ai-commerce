from types import SimpleNamespace
import json

from .test_api import token


def test_day6_ui_is_served(client):
    response = client.get('/ui/')
    assert response.status_code == 200
    assert 'What are you craving?' in response.text
    assert 'Order tracking' in response.text


def test_genie_returns_visible_tool_trace(client, monkeypatch):
    from app import genie
    h = token(client)

    tool_call = SimpleNamespace(
        id='call-search',
        function=SimpleNamespace(name='search_restaurants', arguments=json.dumps({
            'cuisine': None, 'veg_only': False, 'exclude_allergens': [],
            'max_price': None, 'min_rating': 0, 'max_eta': None,
            'min_spice': 0, 'limit': 5
        }))
    )
    tool_message = SimpleNamespace(content=None, tool_calls=[tool_call])
    final_message = SimpleNamespace(content='I found some restaurants.', tool_calls=None)
    responses = iter([
        SimpleNamespace(choices=[SimpleNamespace(message=tool_message)]),
        SimpleNamespace(choices=[SimpleNamespace(message=final_message)]),
    ])

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(
                create=lambda **kwargs: next(responses)))

    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setattr(genie, 'OpenAI', FakeOpenAI)
    monkeypatch.setattr(genie, '_run_tool', lambda *args: [
        {'id': 'r1', 'name': 'Test Restaurant', 'matches': []}
    ])

    response = client.post('/genie/chat', headers=h, json={'message': 'Find dinner'})
    assert response.status_code == 200, response.text
    trace = response.json()['tool_trace']
    assert trace[0]['tool'] == 'search_restaurants'
    assert trace[0]['status'] == 'success'
    assert 'Found 1 restaurant' in trace[0]['summary']
