def notification_hint(unread_count):
    return f"你有 {unread_count} 条未读消息"


if __name__ == "__main__":
    print(notification_hint(3))