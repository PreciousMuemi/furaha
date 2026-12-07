import os


class UssdMenuService:
    @staticmethod
    def _format(prefix: str, message: str) -> str:
        max_length = max(8, int(os.getenv("USSD_MAX_RESPONSE_LENGTH", "182")))
        max_content = max(1, max_length - len(prefix) - 1)
        content = " ".join(message.split())
        if len(content) > max_content:
            content = content[: max_content - 3].rstrip() + "..."
        return f"{prefix} {content}"

    @staticmethod
    def con(message: str) -> str:
        return UssdMenuService._format("CON", message)

    @staticmethod
    def end(message: str) -> str:
        return UssdMenuService._format("END", message)

    @staticmethod
    def worker_main() -> str:
        return UssdMenuService.con(
            "Welcome to Furaha 1 Register 2 Find work 3 My applications "
            "4 My bookings 5 Update profile 6 Help"
        )

    @staticmethod
    def employer_main() -> str:
        return UssdMenuService.con(
            "Welcome to Furaha 1 Register as employer 2 Post a job "
            "3 My jobs 4 Applications received 5 Select worker 6 Help"
        )

    @staticmethod
    def registration_menu() -> str:
        return UssdMenuService.con(
            "Welcome to Furaha 1 Register as worker 2 Register as employer 6 Help"
        )

