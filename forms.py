from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, DateTimeLocalField, IntegerField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, ValidationError
from datetime import datetime


class EventForm(FlaskForm):
    title = StringField('Event Title', validators=[DataRequired(), Length(max=150)])
    description = TextAreaField('Description', validators=[DataRequired(), Length(max=5000)])
    location = StringField('Location', validators=[DataRequired(), Length(max=200)])
    date = DateTimeLocalField('Event Date and Time', format='%Y-%m-%dT%H:%M', validators=[DataRequired()])
    start_time = DateTimeLocalField('Start Time', format='%Y-%m-%dT%H:%M', validators=[DataRequired()])
    end_time = DateTimeLocalField('End Time', format='%Y-%m-%dT%H:%M', validators=[DataRequired()])
    required_skills = TextAreaField('Required Skills (comma-separated)', validators=[Length(max=2000)])
    tasks = TextAreaField('Volunteer Tasks', validators=[Length(max=2000)])
    volunteer_count = IntegerField('Volunteer Count', validators=[DataRequired(), NumberRange(min=1, max=10000)])
    submit = SubmitField('Create Event')

    def validate_date(self, field):
        if field.data and field.data < datetime.now():
            raise ValidationError('The event date must be in the future.')

    def validate_start_time(self, field):
        if field.data and self.date.data and field.data < self.date.data:
            raise ValidationError('Volunteer arrival cannot be before the event date and time.')

    def validate_end_time(self, field):
        if field.data and self.start_time.data and field.data <= self.start_time.data:
            raise ValidationError('Event end must be later than volunteer arrival.')
