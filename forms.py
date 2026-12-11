
from flask_wtf import FlaskForm
import math
from wtforms import (
    StringField,
    TextAreaField,
    DateTimeLocalField,
    IntegerField,
    FloatField,
    SelectField,
    SelectChoice,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    NumberRange,
    ValidationError,
    Optional,
)
from datetime import datetime


class EventForm(FlaskForm):
    title = StringField(
        'Event Title',
        validators=[DataRequired(), Length(max=150)]
    )

    description = TextAreaField(
        'Description',
        validators=[DataRequired(), Length(max=5000)]
    )

    location = StringField(
        'Location',
        validators=[DataRequired(), Length(max=200)]
    )

    gps_latitude = FloatField(
        'GPS latitude',
        validators=[Optional()]
    )

    gps_longitude = FloatField(
        'GPS longitude',
        validators=[Optional()]
    )

    attendance_radius_m = SelectField(
        'Attendance radius',
        choices=[
            SelectChoice('100', '100 metres'),
            SelectChoice('200', '200 metres'),
            SelectChoice('500', '500 metres'),
        ],
        default='100',
        validators=[DataRequired()],
    )

    date = DateTimeLocalField(
        'Event Date and Time',
        format='%Y-%m-%dT%H:%M',
        validators=[DataRequired()]
    )

    start_time = DateTimeLocalField(
        'Start Time',
        format='%Y-%m-%dT%H:%M',
        validators=[DataRequired()]
    )

    end_time = DateTimeLocalField(
        'Event End',
        format='%Y-%m-%dT%H:%M',
        validators=[DataRequired()]
    )

    required_skills = TextAreaField(
        'Required Skills (comma-separated)',
        validators=[Length(max=2000)]
    )

    tasks = TextAreaField(
        'Volunteer Tasks',
        validators=[Length(max=2000)]
    )

    volunteer_count = IntegerField(
        'Volunteer Count',
        validators=[
            DataRequired(),
            NumberRange(min=1, max=10000)
        ]
    )

    submit = SubmitField('Create Event')

    # Validate event date
    def validate_date(self, field):
        if field.data and field.data < datetime.now():
            raise ValidationError(
                'The event date must be in the future.'
            )

    # Volunteer arrival must be before or equal to event start
    def validate_start_time(self, field):
        if (
            field.data
            and self.date.data
            and field.data > self.date.data
        ):
            raise ValidationError(
                'Volunteer arrival cannot be after the event date and time.'
            )

    # Event end must be later than both event start and volunteer arrival
    def validate_end_time(self, field):

        if (
            field.data
            and self.date.data
            and field.data <= self.date.data
        ):
            raise ValidationError(
                'Event end must be later than the event date and time.'
            )

        if (
            field.data
            and self.start_time.data
            and field.data <= self.start_time.data
        ):
            raise ValidationError(
                'Event end must be later than volunteer arrival.'
            )

    # Validate GPS latitude
    def validate_gps_latitude(self, field):
        if field.data is not None and (
            not math.isfinite(field.data)
            or not -90 <= field.data <= 90
        ):
            raise ValidationError(
                'Enter a valid latitude between -90 and 90.'
            )

    # Validate GPS longitude
    def validate_gps_longitude(self, field):
        if field.data is not None and (
            not math.isfinite(field.data)
            or not -180 <= field.data <= 180
        ):
            raise ValidationError(
                'Enter a valid longitude between -180 and 180.'
            )

    # Both GPS coordinates must be provided together
    def validate(self, extra_validators=None):
        valid = super().validate(
            extra_validators=extra_validators
        )

        if (
            self.gps_latitude.data is None
        ) != (
            self.gps_longitude.data is None
        ):
            message = (
                'Enter both GPS latitude and longitude, '
                'or leave both blank.'
            )

            self.gps_latitude.errors.append(message)
            self.gps_longitude.errors.append(message)
            valid = False

        return valid
