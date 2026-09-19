FROM eclipse-temurin:21-jdk AS build
WORKDIR /workspace
COPY .mvn/ .mvn/
COPY mvnw pom.xml ./
COPY capture/pom.xml capture/pom.xml
COPY capture/src/ capture/src/
COPY contracts/openapi.yaml contracts/openapi.yaml
RUN sed -i 's/\r$//' mvnw && chmod +x mvnw && ./mvnw -B -pl capture -DskipTests package

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /workspace/capture/target/capture-0.1.0.jar /app/capture.jar
ENV SERVER_ADDRESS=0.0.0.0
EXPOSE 8085
USER 10001:10001
ENTRYPOINT ["java", "-jar", "/app/capture.jar"]
