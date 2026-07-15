from agents.formatting_agent import FormattingAgent

def test_formatting_landscape():
    agent = FormattingAgent(target_format="landscape")
    x, y, w, h = agent.get_crop_coordinates(1920, 1080)
    assert x == 0
    assert y == 0
    assert w == 1920
    assert h == 1080

def test_formatting_vertical():
    agent = FormattingAgent(target_format="vertical")
    x, y, w, h = agent.get_crop_coordinates(1920, 1080)
    # Target height = 1080. Width = 1080 * 9/16 = 607
    assert w == 607
    assert h == 1080
    assert x == (1920 - 607) // 2
    assert y == 0

if __name__ == "__main__":
    test_formatting_landscape()
    test_formatting_vertical()
    print("Formatting agent tests passed successfully!")
