class EmailDeliveryException(Exception):
    def __init__(self, message: str = "Failed to send email"):
        super().__init__(message)
