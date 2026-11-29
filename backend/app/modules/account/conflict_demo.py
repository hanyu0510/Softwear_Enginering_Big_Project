def notification_hint(unread_count):
    return f"消息中心：你有 {unread_count} 条未读通知，请及时查看"


if __name__ == "__main__":
    print(notification_hint(3))