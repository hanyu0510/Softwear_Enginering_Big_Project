def notification_hint(unread_count):
    return f"消息中心:还有{unread_count}条消息未读"


if __name__ == "__main__":
    print(notification_hint(3))
